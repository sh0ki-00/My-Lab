#!/usr/bin/env python3
"""container_check — Dockerfile と Kubernetes の設定の静的検査。標準の python3 だけで動く（build も適用もしない）。

使い方: container_check.py <ディレクトリかファイル...> [--updates <dependabot.yml>]
        container_check.py --fixture <ディレクトリ>   （*.in を一時ディレクトリへ .in を外して写して見る。image-recipe.in は Dockerfile に写す）
        container_check.py --rules
        container_check.py --selftest
見るファイル: 名前が Dockerfile か *.Dockerfile か Dockerfile.* の物と、apiVersion と kind を持つ *.yaml・*.yml の文書。
規則 CTR-001〜016（番号・重さ・直し方は --rules、決まりと出どころは references/container-rules.md）:
  Dockerfile: 段の分け方、元のイメージの sha256 の固定、更新の仕組み、.dockerignore、数の UID の利用者、書き込んだ秘密、起動の形。
  Kubernetes: 資源の要求と上限、受け付けの確かめ、起動の確かめ、生きているかの確かめ、Pod Security の restricted、
  読み取り専用の root（推奨なので WARN）、止める時間、中断の予算、イメージの版。
例外: そのファイル（YAML は文書）の中に「# container-check:allow CTR-0NN <理由>」と書く。理由が無ければ [例外の理由] で落とす。
出力: FAIL <場所> [<番号> <重さ> <名前>] <内容>。直し方: …、WARN …、最後に RESULT: PASS|FAIL container-check <対象> (…)。
1 件でも FAIL なら終了コード 1。
"""
import json
import pathlib
import re
import shutil
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLE = SKILL / "examples" / "container-order-list"
BAD = SKILL / "evals" / "fixtures" / "bad-container"
DRAIN = "container-check/drain-seconds"
MEASURED = "container-check/startup-measured-seconds"

RULES = [
    ("CTR-001", "HIGH", "段の分け方", "作る段と動かす段に FROM を分け、最後の段は COPY --from で作った物だけを受け取る。最後の段に作る道具（gcc、make、git など）を入れない"),
    ("CTR-002", "HIGH", "元のイメージの固定", "FROM と COPY --from の外のイメージを「名前:版@sha256:<64 桁>」で固定する。latest と版の無い名前を使わない"),
    ("CTR-003", "MEDIUM", "更新の仕組み", "Dependabot の package-ecosystem: docker（その Dockerfile のディレクトリを含む）か Renovate の設定を置く"),
    ("CTR-004", "HIGH", "外す物の一覧", "Dockerfile の隣に .dockerignore を置き、.git と .env を外す（先頭を * にして要る物だけを ! で戻す形でもよい）"),
    ("CTR-005", "HIGH", "root の利用者", "最後の段に「USER 10001」のような数の UID（0 でない）を書く。名前だけの USER は数で書き直す"),
    ("CTR-006", "CRITICAL", "書き込んだ秘密", "秘密は ENV・ARG・COPY・マニフェストの value に書かない。作る時は RUN --mount=type=secret、動く時は Secret の valueFrom か保管庫から渡す。漏れた値は作り直す"),
    ("CTR-007", "MEDIUM", "起動の形", "ENTRYPOINT と CMD を [\"…\", \"…\"] の JSON の形で書き、包むスクリプトは最後の行を exec \"$@\" にする"),
    ("CTR-008", "HIGH", "資源の要求と上限", "どのコンテナにも resources.requests の cpu と memory、resources.limits の memory を書く"),
    ("CTR-009", "HIGH", "受け付けの確かめ", "動き続けるコンテナに readinessProbe を置く"),
    ("CTR-010", "MEDIUM", "起動の確かめ", f"startupProbe には failureThreshold と periodSeconds を書き、Pod の注記 {MEASURED} に実測の秒を書いて、その積を実測より長くする"),
    ("CTR-011", "MEDIUM", "生きているかの確かめ", "livenessProbe は自分の中だけを見る。readinessProbe と同じ道を見ない。DB や下流を呼ぶ命令（pg_isready、curl など）を使わない"),
    ("CTR-012", "HIGH", "Pod Security の restricted", "runAsNonRoot: true、allowPrivilegeEscalation: false、capabilities.drop: [ALL]、seccompProfile.type: RuntimeDefault を書き、hostPath・host の名前空間・privileged・hostPort を使わない"),
    ("CTR-013", "LOW", "読み取り専用の root", "readOnlyRootFilesystem: true にし、書く所は emptyDir で渡す（推奨なので WARN）"),
    ("CTR-014", "HIGH", "止める時間", f"Pod の注記 {DRAIN} に処理の吐き出しの秒を書き、preStop の秒と足して terminationGracePeriodSeconds（既定 30 秒）より短くする"),
    ("CTR-015", "HIGH", "中断の予算", "複製が 2 つ以上の物に PodDisruptionBudget を置き、minAvailable か maxUnavailable の片方だけを書く"),
    ("CTR-016", "HIGH", "イメージの版", "コンテナの image に版か sha256 を書く。latest と版の無い名前を使わない"),
]
RULE = {r[0]: r for r in RULES}
SECRET_NAME = re.compile(r"(PASSWORD|PASSWD|SECRET|TOKEN|API_?KEY|PRIVATE_?KEY|ACCESS_?KEY|CREDENTIALS?)", re.I)
SECRET_OK_SUFFIX = re.compile(r"_(FILE|PATH|DIR|TTL|SECONDS|NAME|ARN)$", re.I)
SECRET_FILE = re.compile(r"(^|/)(\.env(\.[^/]*)?|id_rsa|id_ed25519|[^/]*\.pem|[^/]*\.key|credentials(\.json)?|\.npmrc|\.pypirc|\.netrc)$")
BUILD_TOOL = re.compile(r"(?<![\w.-])(gcc|g\+\+|clang|make|cmake|build-essential|build-base|git)(?![\w.-])")
INSTALL = re.compile(r"(apt-get|apt)\s+install|apk\s+add|(yum|dnf|microdnf)\s+install")
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
ALLOW = re.compile(r"#\s*container-check:allow\s+(CTR-\d{3})(.*)$")
WORKLOADS = {"Deployment", "StatefulSet", "DaemonSet", "ReplicaSet", "Job", "CronJob", "Pod"}
SERVING = {"Deployment", "StatefulSet", "DaemonSet", "ReplicaSet"}
OK_VOLUMES = {"configMap", "csi", "downwardAPI", "emptyDir", "ephemeral", "persistentVolumeClaim", "projected", "secret"}
DOWNSTREAM = re.compile(r"(?<![\w-])(pg_isready|psql|mysql|mysqladmin|redis-cli|mongosh|mongo|nc|curl|wget)(?![\w-])")


class Report:
    def __init__(self, name, swap=None):
        self.name, self.items, self.files, self.swap = name, [], 0, swap

    def add(self, level, where, code, detail, allowed):
        if code in allowed:
            return
        _, sev, title, fix = RULE[code]
        self.raw(level, f"{where} [{code} {sev} {title}] {detail}。直し方: {fix}")

    def raw(self, level, text):
        if self.swap:
            text = text.replace(self.swap[0], self.swap[1])
        self.items.append((level, text))

    def codes(self):
        return {re.search(r"\[(CTR-\d{3}|例外の理由|読めない)", t).group(1) for _, t in self.items if re.search(r"\[(CTR-\d{3}|例外の理由|読めない)", t)}

    def fails(self):
        return [t for lv, t in self.items if lv == "FAIL"]

    def show(self):
        for lv, t in self.items:
            print(f"{lv} {t}")
        n = len(self.fails())
        print(f"RESULT: {'PASS' if n == 0 and self.files else 'FAIL'} container-check {self.name} "
              f"(ファイル {self.files}、規則 {len(RULES)}、FAIL {n}、WARN {len(self.items) - n})")
        return n == 0 and self.files > 0


def allowances(text, where, rep):
    out = set()
    for i, line in enumerate(text.splitlines(), 1):
        m = ALLOW.search(line)
        if m:
            if not m.group(2).strip():
                rep.raw("FAIL", f"{where}:{i} [例外の理由] {m.group(1)} の例外に理由が無い")
            out.add(m.group(1))
    return out


# ---------------- 小さな YAML の読み手（Kubernetes の設定でよく使う形だけ）----------------
class YamlError(Exception):
    pass


class Map(dict):
    line = 0


class Seq(list):
    line = 0


def strip_comment(s):
    q, out = None, []
    for i, ch in enumerate(s):
        if q:
            if ch == q:
                q = None
        elif ch in "\"'":
            q = ch
        elif ch == "#" and (i == 0 or s[i - 1] in " \t"):
            break
        out.append(ch)
    return "".join(out).rstrip()


KEY = re.compile(r"""^("[^"]*"|'[^']*'|[^\s"'#\-\[\]{}][^:]*?|-[^\s][^:]*?)\s*:(\s+(.*))?$""")


def scalar(v, ln):
    v = v.strip()
    if v == "" or v in ("~", "null", "Null", "NULL"):
        return None
    if v[0] in "&*!|>" and not v.startswith(">="):
        raise YamlError(f"{ln} 行の「{v[:12]}」は読めない形（アンカー・別名・型の印・鍵と同じ行に無い複数行の文字）")
    if v.startswith('"'):
        try:
            return json.loads(v)
        except ValueError:
            raise YamlError(f"{ln} 行の引用が閉じていない")
    if v.startswith("'"):
        if not v.endswith("'") or len(v) < 2:
            raise YamlError(f"{ln} 行の引用が閉じていない")
        return v[1:-1].replace("''", "'")
    if v.startswith("["):
        if not v.endswith("]"):
            raise YamlError(f"{ln} 行の [ が同じ行で閉じていない")
        body = v[1:-1].strip()
        s = Seq(scalar(x, ln) for x in split_flow(body, ln)) if body else Seq()
        s.line = ln
        return s
    if v.startswith("{"):
        if not v.endswith("}"):
            raise YamlError(f"{ln} 行の {{ が同じ行で閉じていない")
        m = Map()
        m.line = ln
        body = v[1:-1].strip()
        for part in (split_flow(body, ln) if body else []):
            k, _, val = part.partition(":")
            m[scalar(k, ln)] = scalar(val, ln)
        return m
    if v in ("true", "True", "TRUE"):
        return True
    if v in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?\d+", v):
        return int(v)
    return v


def split_flow(body, ln):
    parts, depth, q, cur = [], 0, None, []
    for ch in body:
        if q:
            q = None if ch == q else q
        elif ch in "\"'":
            q = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
            continue
        cur.append(ch)
    parts.append("".join(cur))
    if depth or q:
        raise YamlError(f"{ln} 行の [ か {{ か引用が閉じていない")
    return [p.strip() for p in parts if p.strip()]


def yaml_docs(text):
    """文書ごとに (始まりの行, 値, 生の文) を返す"""
    docs, cur, start = [], [], 1
    for i, raw in enumerate(text.splitlines(), 1):
        if raw.rstrip() in ("---", "...") or raw.startswith("--- "):
            docs.append((start, cur))
            cur, start = [], i + 1
            continue
        cur.append((i, raw))
    docs.append((start, cur))
    out = []
    for start, lines in docs:
        body = "\n".join(r for _, r in lines)
        items = []
        for i, raw in lines:
            if "\t" in raw[: len(raw) - len(raw.lstrip())]:
                raise YamlError(f"{i} 行の字下げにタブがある")
            s = strip_comment(raw)
            if s.strip():
                items.append([i, len(s) - len(s.lstrip()), s.strip(), raw])
        if not items:
            continue
        val, pos = block(items, 0, items[0][1])
        if pos != len(items):
            raise YamlError(f"{items[pos][0]} 行の字下げが合わない")
        out.append((start, val, body))
    return out


def block(items, i, ind):
    if items[i][2] == "-" or items[i][2].startswith("- "):
        return seq(items, i, ind)
    return mapping(items, i, ind)


def block_scalar(items, i, ind):
    j, parts = i + 1, []
    while j < len(items) and items[j][1] > ind:
        parts.append(items[j][3].strip())
        j += 1
    return "\n".join(parts), j


def mapping(items, i, ind):
    m = Map()
    m.line = items[i][0]
    while i < len(items) and items[i][1] == ind:
        ln, _, s, _ = items[i]
        if s == "-" or s.startswith("- "):
            break
        km = KEY.match(s)
        if not km:
            raise YamlError(f"{ln} 行の「{s[:20]}」を鍵と値に分けられない")
        key = scalar(km.group(1), ln) if km.group(1)[0] in "\"'" else km.group(1).strip()
        rest = (km.group(3) or "").strip()
        if rest in ("|", "|-", "|+", ">", ">-", ">+"):
            m[key], i = block_scalar(items, i, ind)
            continue
        if rest:
            m[key] = scalar(rest, ln)
            i += 1
            continue
        i += 1
        if i < len(items) and items[i][1] > ind:
            m[key], i = block(items, i, items[i][1])
        elif i < len(items) and items[i][1] == ind and (items[i][2] == "-" or items[i][2].startswith("- ")):
            m[key], i = seq(items, i, ind)
        else:
            m[key] = None
    if i < len(items) and items[i][1] > ind:
        raise YamlError(f"{items[i][0]} 行の字下げが合わない")
    return m, i


def seq(items, i, ind):
    s = Seq()
    s.line = items[i][0]
    while i < len(items) and items[i][1] == ind and (items[i][2] == "-" or items[i][2].startswith("- ")):
        ln, _, text, raw = items[i]
        rest = text[1:]
        lead = len(rest) - len(rest.lstrip())
        rest = rest.strip()
        if not rest:
            i += 1
            if i < len(items) and items[i][1] > ind:
                v, i = block(items, i, items[i][1])
            else:
                v = None
            s.append(v)
            continue
        if rest in ("|", "|-", "|+", ">", ">-", ">+"):
            v, i = block_scalar(items, i, ind)
            s.append(v)
            continue
        if KEY.match(rest):
            items[i] = [ln, ind + 1 + lead, rest, raw]
            v, i = mapping(items, i, ind + 1 + lead)
            s.append(v)
            continue
        s.append(scalar(rest, ln))
        i += 1
    return s, i


# ---------------- Dockerfile ----------------
def dockerfile_lines(text):
    """続きの行（\\）をつないだ (行番号, 命令, 引数) の並び。注釈と空行は外す"""
    out, buf, start = [], "", 0
    for i, raw in enumerate(text.splitlines(), 1):
        s = raw.strip()
        if not buf and (not s or s.startswith("#")):
            continue
        if buf and s.startswith("#"):
            continue
        if not buf:
            start = i
        if s.endswith("\\"):
            buf += s[:-1] + " "
            continue
        buf += s
        word, _, arg = buf.partition(" ")
        out.append((start, word.upper(), arg.strip()))
        buf = ""
    if buf:
        word, _, arg = buf.partition(" ")
        out.append((start, word.upper(), arg.strip()))
    return out


def flags(arg):
    """--x=y の旗を外した残りと旗の辞書"""
    fl, parts = {}, arg.split()
    while parts and parts[0].startswith("--"):
        k, _, v = parts.pop(0)[2:].partition("=")
        fl[k] = v
    return fl, parts


def image_problem(ref):
    if "$" in ref:
        return "var"
    if DIGEST.search(ref):
        return None
    name = ref.split("/")[-1]
    if ":" not in name:
        return "版が無い"
    if name.endswith(":latest"):
        return "latest"
    return "sha256 が無い"


def find_updates(dockerfile, root, given):
    """更新の仕組みの設定が、この Dockerfile のディレクトリを含むか"""
    ddir = dockerfile.parent.resolve()
    cands = []
    if given:
        cands.append((pathlib.Path(given), pathlib.Path(root).resolve()))
    p = ddir
    while True:
        for name in (".github/dependabot.yml", ".github/dependabot.yaml"):
            if (p / name).is_file():
                cands.append((p / name, p))
        for name in ("renovate.json", "renovate.json5", ".renovaterc", ".renovaterc.json", ".github/renovate.json"):
            if (p / name).is_file():
                return True
        if (p / ".git").exists() or p.parent == p:
            break
        p = p.parent
    for cfg, base in cands:
        try:
            docs = yaml_docs(cfg.read_text(encoding="utf-8"))
        except (OSError, YamlError):
            continue
        try:
            rel = "/" + str(ddir.relative_to(base)).replace("\\", "/")
        except ValueError:
            continue
        rel = "/" if rel == "/." else rel
        for _, d, _ in docs:
            for u in (d.get("updates") or []) if isinstance(d, dict) else []:
                if not isinstance(u, dict) or u.get("package-ecosystem") != "docker":
                    continue
                dirs = [u.get("directory")] + list(u.get("directories") or [])
                for x in dirs:
                    if not isinstance(x, str):
                        continue
                    x = x.rstrip("/") or "/"
                    if x in ("/**", "**") or x == rel or (x.endswith("/**") and (rel + "/").startswith(x[:-2])):
                        return True
    return False


def check_dockerfile(path, root, updates, rep):
    text = path.read_text(encoding="utf-8")
    where = str(path)
    allowed = allowances(text, where, rep)
    ins = dockerfile_lines(text)
    stages, aliases = [], set()
    for ln, word, arg in ins:
        if word == "FROM":
            fl, parts = flags(arg)
            ref = parts[0] if parts else ""
            alias = parts[2].lower() if len(parts) >= 3 and parts[1].upper() == "AS" else None
            stages.append({"line": ln, "ref": ref, "alias": alias, "ins": []})
            if ref.lower() not in aliases and ref != "scratch":
                prob = image_problem(ref)
                if prob == "var":
                    rep.raw("WARN", f"{where}:{ln} [CTR-002 HIGH 元のイメージの固定] 元のイメージ「{ref}」は変数で、固定を確かめられない")
                elif prob:
                    rep.add("FAIL", f"{where}:{ln}", "CTR-002", f"元のイメージ「{ref}」に{prob}" if prob != "latest" else f"元のイメージ「{ref}」が latest", allowed)
            if alias:
                aliases.add(alias)
        elif stages:
            stages[-1]["ins"].append((ln, word, arg))
    if not stages:
        rep.raw("FAIL", f"{where} [読めない] FROM が無い")
        return
    last = stages[-1]
    copies_from = [a for _, w, a in last["ins"] if w in ("COPY", "ADD") and "--from=" in a]
    if len(stages) < 2:
        rep.add("FAIL", f"{where}:{last['line']}", "CTR-001", "FROM が 1 つで、作る段と動かす段が分かれていない", allowed)
    elif not copies_from:
        rep.add("FAIL", f"{where}:{last['line']}", "CTR-001", "最後の段が前の段から COPY --from で受け取っていない", allowed)
    for ln, w, a in last["ins"]:
        if w == "RUN" and INSTALL.search(a):
            m = BUILD_TOOL.search(a)
            if m:
                rep.add("FAIL", f"{where}:{ln}", "CTR-001", f"最後の段で作る道具「{m.group(1)}」を入れている", allowed)
    for st in stages:
        for ln, w, a in st["ins"]:
            if w in ("COPY", "ADD"):
                fl, parts = flags(a)
                src = fl.get("from", "")
                if src and src.lower() not in aliases and not src.isdigit():
                    prob = image_problem(src)
                    if prob and prob != "var":
                        rep.add("FAIL", f"{where}:{ln}", "CTR-002", f"COPY --from の外のイメージ「{src}」に{prob}", allowed)
                srcs = parts[:-1] if not a.lstrip().startswith("[") else []
                for s in srcs:
                    if SECRET_FILE.search(s):
                        rep.add("FAIL", f"{where}:{ln}", "CTR-006", f"{w} で秘密の形のファイル「{s}」をイメージに入れている", allowed)
            if w in ("ENV", "ARG"):
                for key in env_keys(w, a):
                    if SECRET_NAME.search(key) and not SECRET_OK_SUFFIX.search(key):
                        rep.add("FAIL", f"{where}:{ln}", "CTR-006", f"{w} の「{key}」は秘密の名前で、イメージの履歴に残る", allowed)
    if not find_updates(path, root, updates):
        rep.add("FAIL", f"{where}:{stages[0]['line']}", "CTR-003", "Dependabot（docker）か Renovate の設定が見つからない", allowed)
    ign = [path.parent / ".dockerignore", path.parent / f"{path.name}.dockerignore"]
    ign = next((p for p in ign if p.is_file()), None)
    if ign is None:
        rep.add("FAIL", f"{where}:1", "CTR-004", "Dockerfile の隣に .dockerignore が無い", allowed)
    else:
        pats = [x.strip() for x in ign.read_text(encoding="utf-8").splitlines() if x.strip() and not x.strip().startswith("#")]
        star = bool(pats) and pats[0] in ("*", "**", "**/*")
        def covers(names):
            if star:
                return not any(p.lstrip("!").strip("/") in names for p in pats if p.startswith("!"))
            return any(p.lstrip("/").rstrip("/").removeprefix("**/") in names for p in pats)
        for label, names in ((".git", {".git"}), (".env", {".env", ".env*", "*.env", ".env.*"})):
            if not covers(names):
                rep.add("FAIL", str(ign), "CTR-004", f".dockerignore が {label} を外していない", allowed)
    users = [(ln, a) for ln, w, a in last["ins"] if w == "USER"]
    if not users:
        rep.add("FAIL", f"{where}:{last['line']}", "CTR-005", "最後の段に USER が無く、root で動く", allowed)
    else:
        ln, a = users[-1]
        u = a.split(":")[0].strip()
        if not u.isdigit():
            rep.add("FAIL", f"{where}:{ln}", "CTR-005", f"USER「{a}」が数の UID でない（Kubernetes の runAsNonRoot が確かめられない）", allowed)
        elif int(u) == 0:
            rep.add("FAIL", f"{where}:{ln}", "CTR-005", "USER が 0（root）", allowed)
    for ln, w, a in last["ins"]:
        if w in ("ENTRYPOINT", "CMD"):
            try:
                v = json.loads(a)
                ok = isinstance(v, list) and all(isinstance(x, str) for x in v)
            except ValueError:
                ok, v = False, None
            if not ok:
                rep.add("FAIL", f"{where}:{ln}", "CTR-007", f"{w} が JSON の形でなく、シェルが PID 1 になって止める合図が届かない", allowed)
            elif w == "ENTRYPOINT" and v and v[0].endswith(".sh"):
                script = path.parent / pathlib.Path(v[0]).name
                if script.is_file():
                    body = [x.strip() for x in script.read_text(encoding="utf-8").splitlines() if x.strip() and not x.strip().startswith("#")]
                    if not body or not re.fullmatch(r'exec\s+"\$@"', body[-1]):
                        rep.add("FAIL", f"{script}", "CTR-007", f"包むスクリプト {script.name} の最後の行が exec \"$@\" でない", allowed)


def env_keys(word, arg):
    if word == "ARG":
        return [arg.split("=")[0].strip()] if arg else []
    if "=" in arg.split(" ")[0]:
        return [m.group(1) for m in re.finditer(r"(?:^|\s)([A-Za-z_][\w.-]*)=", arg)]
    return [arg.split()[0]] if arg.split() else []


# ---------------- Kubernetes ----------------
def pod_spec(kind, d):
    spec = d.get("spec") or {}
    if kind == "Pod":
        return spec, d.get("metadata") or {}
    if kind == "CronJob":
        tmpl = ((spec.get("jobTemplate") or {}).get("spec") or {}).get("template") or {}
    else:
        tmpl = spec.get("template") or {}
    return tmpl.get("spec") or {}, tmpl.get("metadata") or {}


def g(d, *keys):
    for k in keys:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def secs(v):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def prestop_seconds(c):
    pre = g(c, "lifecycle", "preStop") or {}
    s = secs(g(pre, "sleep", "seconds"))
    if s is not None:
        return s
    cmd = " ".join(str(x) for x in (g(pre, "exec", "command") or []))
    m = re.search(r"sleep\s+(\d+)", cmd)
    return int(m.group(1)) if m else 0


def check_workload(path, kind, d, allowed, rep):
    where = f"{path}:{d.line}"
    spec, meta = pod_spec(kind, d)
    name = g(d, "metadata", "name") or "?"
    ann = meta.get("annotations") or {}
    psc = spec.get("securityContext") or {}
    conts = [("", c) for c in (spec.get("containers") or [])] + [("初期化の", c) for c in (spec.get("initContainers") or [])]
    if not conts:
        rep.raw("FAIL", f"{where} [読めない] {kind} {name} にコンテナが無い")
        return
    for flag in ("hostNetwork", "hostPID", "hostIPC"):
        if spec.get(flag) is True:
            rep.add("FAIL", where, "CTR-012", f"{kind} {name} が {flag}: true", allowed)
    for v in spec.get("volumes") or []:
        bad = [k for k in v if k != "name" and k not in OK_VOLUMES]
        if bad:
            rep.add("FAIL", where, "CTR-012", f"{kind} {name} の volume「{v.get('name')}」が restricted で許されない型（{', '.join(bad)}）", allowed)
    if secs(psc.get("runAsUser")) == 0:
        rep.add("FAIL", where, "CTR-012", f"{kind} {name} の Pod が runAsUser: 0", allowed)
    grace = secs(spec.get("terminationGracePeriodSeconds"))
    grace = 30 if grace is None else grace
    longest_pre = 0
    for pre, c in conts:
        cn = f"{kind} {name} の{pre}コンテナ {c.get('name', '?')}"
        where = f"{path}:{getattr(c, 'line', d.line)}"
        img = c.get("image") or ""
        prob = image_problem(img) if img else "版が無い"
        if prob in ("版が無い", "latest"):
            rep.add("FAIL", where, "CTR-016", f"{cn} の image「{img}」に版が無い" if prob != "latest" else f"{cn} の image「{img}」が latest", allowed)
        res = c.get("resources") or {}
        miss = [k for k, ok in (("requests.cpu", g(res, "requests", "cpu")), ("requests.memory", g(res, "requests", "memory")),
                                 ("limits.memory", g(res, "limits", "memory"))) if ok in (None, "")]
        if miss:
            rep.add("FAIL", where, "CTR-008", f"{cn} に {', '.join(miss)} が無い", allowed)
        sc = c.get("securityContext") or {}
        nonroot = sc.get("runAsNonRoot", psc.get("runAsNonRoot"))
        if nonroot is not True:
            rep.add("FAIL", where, "CTR-012", f"{cn} に runAsNonRoot: true が無い", allowed)
        if secs(sc.get("runAsUser")) == 0:
            rep.add("FAIL", where, "CTR-012", f"{cn} が runAsUser: 0", allowed)
        if sc.get("allowPrivilegeEscalation") is not False:
            rep.add("FAIL", where, "CTR-012", f"{cn} に allowPrivilegeEscalation: false が無い", allowed)
        if sc.get("privileged") is True:
            rep.add("FAIL", where, "CTR-012", f"{cn} が privileged: true", allowed)
        drop = [str(x) for x in (g(sc, "capabilities", "drop") or [])]
        add = [str(x) for x in (g(sc, "capabilities", "add") or [])]
        if "ALL" not in drop:
            rep.add("FAIL", where, "CTR-012", f"{cn} が capabilities.drop に ALL を書いていない", allowed)
        if [x for x in add if x != "NET_BIND_SERVICE"]:
            rep.add("FAIL", where, "CTR-012", f"{cn} が capabilities.add に NET_BIND_SERVICE の外（{', '.join(add)}）を足している", allowed)
        seccomp = g(sc, "seccompProfile", "type") or g(psc, "seccompProfile", "type")
        if seccomp not in ("RuntimeDefault", "Localhost"):
            rep.add("FAIL", where, "CTR-012", f"{cn} の seccompProfile.type が RuntimeDefault でも Localhost でもない", allowed)
        if any(secs(p.get("hostPort")) for p in (c.get("ports") or []) if isinstance(p, dict)):
            rep.add("FAIL", where, "CTR-012", f"{cn} が hostPort を使う", allowed)
        if sc.get("readOnlyRootFilesystem") is not True:
            rep.add("WARN", where, "CTR-013", f"{cn} に readOnlyRootFilesystem: true が無い", allowed)
        for e in c.get("env") or []:
            if isinstance(e, dict) and SECRET_NAME.search(str(e.get("name", ""))) and not SECRET_OK_SUFFIX.search(str(e.get("name", ""))) \
                    and e.get("value") not in (None, ""):
                rep.add("FAIL", where, "CTR-006", f"{cn} の env「{e.get('name')}」に値をそのまま書いている", allowed)
        if pre or kind not in SERVING:
            continue
        ready, live, start = c.get("readinessProbe"), c.get("livenessProbe"), c.get("startupProbe")
        if not ready:
            rep.add("FAIL", where, "CTR-009", f"{cn} に readinessProbe が無い", allowed)
        if live:
            lp, rp = g(live, "httpGet", "path"), g(ready, "httpGet", "path")
            if lp and lp == rp and g(live, "httpGet", "port") == g(ready, "httpGet", "port"):
                rep.add("FAIL", where, "CTR-011", f"{cn} の livenessProbe が readinessProbe と同じ道「{lp}」を見る", allowed)
            cmd = " ".join(str(x) for x in (g(live, "exec", "command") or []))
            m = DOWNSTREAM.search(cmd)
            if m:
                rep.add("FAIL", where, "CTR-011", f"{cn} の livenessProbe が「{m.group(1)}」で外を呼ぶ", allowed)
        if start:
            ft, ps = secs(start.get("failureThreshold")), secs(start.get("periodSeconds"))
            measured = secs(ann.get(MEASURED))
            if ft is None or ps is None:
                rep.add("FAIL", where, "CTR-010", f"{cn} の startupProbe に failureThreshold と periodSeconds の両方が無い", allowed)
            elif measured is None:
                rep.add("FAIL", where, "CTR-010", f"{kind} {name} の注記 {MEASURED} に起動の実測の秒が無い", allowed)
            elif ft * ps <= measured:
                rep.add("FAIL", where, "CTR-010", f"{cn} の startupProbe の上限 {ft * ps} 秒が、実測 {measured} 秒より長くない", allowed)
        longest_pre = max(longest_pre, prestop_seconds(c))
    where = f"{path}:{d.line}"
    if kind in SERVING:
        drain = secs(ann.get(DRAIN))
        if drain is None:
            rep.add("FAIL", where, "CTR-014", f"{kind} {name} の注記 {DRAIN} に吐き出しの秒が無い", allowed)
        elif longest_pre + drain >= grace:
            rep.add("FAIL", where, "CTR-014", f"{kind} {name} の preStop {longest_pre} 秒と吐き出し {drain} 秒の和が、猶予 {grace} 秒より短くない", allowed)


def check_k8s(files, rep):
    pdbs, scaled = [], []
    for path in files:
        text = path.read_text(encoding="utf-8")
        try:
            docs = yaml_docs(text)
        except YamlError as e:
            if re.search(r"^\s*apiVersion\s*:", text, re.M) and re.search(r"^\s*kind\s*:", text, re.M):
                rep.files += 1
                rep.raw("FAIL", f"{path} [読めない] {e}")
            continue
        counted = False
        for start, d, body in docs:
            if not isinstance(d, dict) or "apiVersion" not in d or "kind" not in d:
                continue
            if not counted:
                rep.files += 1
                counted = True
            kind = d.get("kind")
            where = f"{path}:{d.line}"
            allowed = allowances(body, where, rep)
            ns = g(d, "metadata", "namespace") or "default"
            if kind == "PodDisruptionBudget":
                spec = d.get("spec") or {}
                both = ("minAvailable" in spec) + ("maxUnavailable" in spec)
                if both != 1:
                    rep.add("FAIL", where, "CTR-015", f"PodDisruptionBudget {g(d, 'metadata', 'name')} に minAvailable と maxUnavailable の{'両方' if both == 2 else 'どちらも無い'}", allowed)
                pdbs.append((ns, g(spec, "selector", "matchLabels") or {}))
            elif kind in WORKLOADS:
                check_workload(path, kind, d, allowed, rep)
                reps = secs(g(d, "spec", "replicas"))
                if kind in ("Deployment", "StatefulSet") and reps is not None and reps >= 2:
                    labels = g(pod_spec(kind, d)[1], "labels") or {}
                    scaled.append((where, kind, g(d, "metadata", "name"), ns, labels, allowed))
    for where, kind, name, ns, labels, allowed in scaled:
        if not any(pns == ns and sel and all(labels.get(k) == v for k, v in sel.items()) for pns, sel in pdbs):
            rep.add("FAIL", where, "CTR-015", f"{kind} {name} は複製が 2 つ以上なのに、合う PodDisruptionBudget が無い", allowed)


def is_dockerfile(p):
    n = p.name
    return n == "Dockerfile" or n.endswith(".Dockerfile") or (n.startswith("Dockerfile.") and not n.endswith((".dockerignore", ".in")))


def collect(args):
    docker, yamls = [], []
    for a in args:
        p = pathlib.Path(a)
        files = [p] if p.is_file() else sorted(x for x in p.rglob("*") if x.is_file() and not {".git", "node_modules"} & set(x.parts))
        for f in files:
            if is_dockerfile(f):
                docker.append(f)
            elif f.suffix in (".yaml", ".yml") and ".github" not in f.parts and f.name not in ("dependabot.yml", "dependabot.yaml"):
                yamls.append(f)
    return docker, yamls


def run(args, updates=None, label=None):
    rep = Report(label or " ".join(args), (args[0], label) if label else None)
    docker, yamls = collect(args)
    root = args[0] if pathlib.Path(args[0]).is_dir() else str(pathlib.Path(args[0]).parent)
    for f in docker:
        rep.files += 1
        check_dockerfile(f, root, updates, rep)
    check_k8s(yamls, rep)
    if rep.files == 0:
        rep.raw("FAIL", f"{rep.name} [読めない] Dockerfile も Kubernetes の設定も見つからない")
    return rep


FIXTURE_NAMES = {"image-recipe": "Dockerfile"}  # 外の検査（trivy）が負例を拾わないよう、名前を変えて置く


def from_fixture(src):
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="container-fixture-"))
    for f in pathlib.Path(src).rglob("*.in"):
        dst = tmp / f.relative_to(src).with_name(FIXTURE_NAMES.get(f.name[:-3], f.name[:-3]))
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, dst)
    return tmp


VARIANTS = [
    ("段が 1 つ", ("FROM python:3.13-slim@sha256:" + "1" * 64 + " AS build\n", ""), "CTR-001"),
    ("元のイメージが latest", ("FROM python:3.13-slim@sha256:" + "2" * 64, "FROM python:latest"), "CTR-002"),
    ("USER が名前", ("USER 10001:10001", "USER app"), "CTR-005"),
    ("ENV に秘密", ("ENV PYTHONUNBUFFERED=1", "ENV PYTHONUNBUFFERED=1 API_TOKEN=changeme"), "CTR-006"),
    ("CMD がシェルの形", ('CMD ["python3", "-m", "order_list_api", "--port", "8080"]', "CMD python3 -m order_list_api --port 8080"), "CTR-007"),
    ("最後の段に gcc", ("USER 10001:10001", "RUN apt-get install -y --no-install-recommends gcc\nUSER 10001:10001"), "CTR-001"),
]
K8S_VARIANTS = [
    ("メモリの上限が無い", ("            limits:\n              memory: 256Mi\n", ""), "CTR-008"),
    ("readiness が無い", ("          readinessProbe:\n            httpGet:\n              path: /ready\n              port: 8080\n            periodSeconds: 5\n", ""), "CTR-009"),
    ("liveness が readiness と同じ道", ("          livenessProbe:\n            httpGet:\n              path: /live",
                                     "          livenessProbe:\n            httpGet:\n              path: /ready"), "CTR-011"),
    ("権限の昇格を許す", ("            allowPrivilegeEscalation: false", "            allowPrivilegeEscalation: true"), "CTR-012"),
    ("seccomp が無い", ("        seccompProfile:\n          type: RuntimeDefault\n", ""), "CTR-012"),
    ("猶予を超える", ('        container-check/drain-seconds: "15"', '        container-check/drain-seconds: "40"'), "CTR-014"),
    ("起動の実測が無い", ('        container-check/startup-measured-seconds: "24"\n', ""), "CTR-010"),
    ("PDB の両方", ("  minAvailable: 2\n", "  minAvailable: 2\n  maxUnavailable: 1\n"), "CTR-015"),
    ("image が latest", ("image: registry.example.com/order-list-api:1.4.2@sha256:" + "4" * 64, "image: registry.example.com/order-list-api:latest"), "CTR-016"),
]
BAD_EXPECT = {f"CTR-{n:03d}" for n in range(1, 17)} | {"例外の理由"}


def selftest():
    ok, n = True, 1
    good = run([str(EXAMPLE)], updates=str(EXAMPLE / "dependabot.yml"))
    if good.fails() or good.files != 2:
        ok = False
        print(f"FAIL selftest container-check: 完成例が落ちた（ファイル {good.files}）: {good.fails()}")
    if "CTR-013" in good.codes():
        ok = False
        print("FAIL selftest container-check: 完成例に読み取り専用の root の WARN が出た")
    df, k8 = (EXAMPLE / "Dockerfile").read_text(encoding="utf-8"), (EXAMPLE / "deploy.yaml").read_text(encoding="utf-8")
    for group, base, target in ((VARIANTS, df, "Dockerfile"), (K8S_VARIANTS, k8, "deploy.yaml")):
        for label, (a, b), code in group:
            n += 1
            if a not in base:
                ok = False
                print(f"FAIL selftest container-check: 「{label}」の置き換え元が完成例に無い")
                continue
            with tempfile.TemporaryDirectory() as tmp:
                shutil.copytree(EXAMPLE, tmp, dirs_exist_ok=True)
                (pathlib.Path(tmp) / target).write_text(base.replace(a, b, 1), encoding="utf-8")
                got = run([tmp], updates=str(pathlib.Path(tmp) / "dependabot.yml")).codes()
            if code not in got:
                ok = False
                print(f"FAIL selftest container-check: 「{label}」が [{code}] で落ちない（検出: {sorted(got)}）")
    n += 1
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree(EXAMPLE, tmp, dirs_exist_ok=True)
        got = run([tmp]).codes()
    if "CTR-003" not in got:
        ok = False
        print(f"FAIL selftest container-check: 更新の設定を渡さないと [CTR-003] で落ちるはずが落ちない（検出: {sorted(got)}）")
    n += 1
    tmp = from_fixture(BAD)
    try:
        got = run([str(tmp)]).codes()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if not BAD_EXPECT <= got:
        ok = False
        print(f"FAIL selftest container-check: 負例で落ちない規則がある: {sorted(BAD_EXPECT - got)}")
    n += 1
    got = yaml_docs("c:\n  - /bin/sh\n  - |\n    echo a\n    exec b\nd: {e: [x, \"y\"]}\n")[0][1]
    if got != {"c": ["/bin/sh", "echo a\nexec b"], "d": {"e": ["x", "y"]}}:
        ok = False
        print(f"FAIL selftest container-check: 列の中の複数行の文字か入れ子の流れの形を読み違えた: {got}")
    n += 1
    try:
        yaml_docs("a: &x 1\nb: *x\n")
        ok = False
        print("FAIL selftest container-check: アンカーの YAML を読めない形として落とさない")
    except YamlError:
        pass
    print(f"RESULT: {'PASS' if ok else 'FAIL'} container-check --selftest ({n} 例)")
    return ok


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    if argv == ["--rules"]:
        print("| 番号 | 重さ | 名前 | 直し方 |\n|---|---|---|---|")
        for r in RULES:
            print("| " + " | ".join(r) + " |")
        return 0
    updates = None
    if "--updates" in argv:
        i = argv.index("--updates")
        if i + 1 >= len(argv):
            print("--updates に dependabot.yml を渡す")
            return 2
        updates = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    if argv and argv[0] == "--fixture":
        if len(argv) != 2:
            print("--fixture には ディレクトリを 1 つ渡す")
            return 2
        tmp = from_fixture(argv[1])
        try:
            return 0 if run([str(tmp)], updates, label=argv[1]).show() else 1
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    missing = [a for a in argv if not pathlib.Path(a).exists()]
    if missing:
        for a in missing:
            print(f"FAIL {a} [読めない] ファイルもディレクトリも無い")
        return 1
    return 0 if run(argv, updates).show() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
