#!/usr/bin/env python3
"""crypto-check: 暗号の使い方の誤りを、コードの足した行から落とす。決まりは skills/crypto/references/crypto-rules.md にある。

使い方:
  crypto-check.sh [--base <ブランチ>] [ファイルかディレクトリ…]   既定。<ブランチ> との分岐点から作業ツリーまでの差分の、足した行だけを見る
  crypto-check.sh --all [ファイルかディレクトリ…]                ファイルの全部の行を見る。引数が無ければ git が追う全部
  crypto-check.sh --table <設計書.md>…                          設計書の暗号の表（守る物・方式・鍵の置き場・入れ替え・漏れたときの作り直し・
                                                                 守る年数・量子への備え）を見る。後ろの 2 列が無い古い表は WARN
  crypto-check.sh --selftest
言語: Python（.py）、JavaScript（.js .mjs .cjs .jsx）、TypeScript（.ts .mts .cts .tsx）、シェル（.sh .bash と、bash か sh の shebang）、C#（.cs）。
シェルは openssl のコマンドの使い方と、証明書の検証を切る curl と wget の印を見る。
C# は skills/csharp/scripts/cs_common.py の字句で文字列とコメントを分けてから、System.Security.Cryptography の型の使い方、
証明書の検証の呼び戻し、JWT の検証の設定を見る。
TLS の鍵交換の群の指定（nginx・Apache・OpenSSL の設定の .conf と .cnf、Node の ecdhCurve、Go の .go の CurvePreferences）に
ML-KEM の組が無いと [鍵交換] の WARN、標準になる前の Kyber の名前は全部の言語で [古い方式] の FAIL にする。
暗号でない用途の MD5 と SHA-1 と乱数は、注釈「# 暗号ではない: 理由」（JavaScript・TypeScript・C# は「// 暗号ではない: 理由」）が
同じ行か直前の行にあれば通す。パスワードの速いハッシュ、証明書、比較、JWT、nonce、モード、RSA は注釈で通さない。
出力: FAIL <ファイル>:<行> [<決まり>] <直し方> と WARN の行、最後に RESULT: PASS|FAIL crypto-check (...)。FAIL が 1 件でもあれば終了コード 1。
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
CASES = SKILL / "evals" / "fixtures" / "cases.txt"
SAFE_EXAMPLE = SKILL / "examples" / "safe-usage.md"
TABLE_EXAMPLE = SKILL / "examples" / "crypto-table-example.md"
TABLE_TEMPLATE = SKILL / "templates" / "crypto-table.md"

EXT = {".py": "py", ".js": "js", ".mjs": "js", ".cjs": "js", ".jsx": "js",
       ".ts": "js", ".mts": "js", ".cts": "js", ".tsx": "js", ".sh": "sh", ".bash": "sh",
       ".conf": "conf", ".cnf": "conf", ".go": "go", ".cs": "cs"}
sys.path.insert(0, str(SKILL.parent / "csharp" / "scripts"))
try:
    import cs_common  # C# の字句の部品。skills/csharp が持ち主で、ここでは読むだけ
except ImportError:
    cs_common = None
SKIP_DIRS = {"node_modules", ".git", "dist", "build", ".venv", "venv", "__pycache__"}
ANNOT = re.compile(r"(#|//)\s*暗号ではない\s*[:：]\s*\S")
EXEMPT_RULES = {"ハッシュ", "乱数"}  # 注釈で通す決まり
KEYWORDS = re.compile(r"token|secret|key|passw|pwd|nonce|\biv\b|salt|otp|session|reset|csrf|signature|\bsig\b|invite|verif|\bpin\b|auth",
                      re.I)
PASSWORD = re.compile(r"passw|\bpwd\b|\bpw\b", re.I)
MIN_RSA = 3072


def lang_of(path):
    p = pathlib.Path(path)
    if p.suffix in EXT:
        return EXT[p.suffix]
    if p.suffix:
        return None
    try:
        with open(p, "rb") as f:
            head = f.readline(200)
    except OSError:
        return None
    return "sh" if re.match(rb"#!.*\b(ba)?sh\b", head) else None


def strip_comment(line, lang):
    """行の注釈を外す。文字列の中の # と // は、前が空白のときだけ注釈と見る（URL の // は残る）。"""
    s = line.strip()
    if lang in ("py", "sh", "conf"):
        if s.startswith("#"):
            return ""
        return re.split(r"\s#\s", line, maxsplit=1)[0]
    if s.startswith(("//", "*", "/*")):
        return ""
    return re.split(r"(?<=[\s;)}])//", line, maxsplit=1)[0]


class Finding:
    def __init__(self, line, rule, text, warn=False):
        self.line, self.rule, self.text, self.warn = line, rule, text, warn


def call_text(code, start, limit=800):
    """start（開き括弧の位置）から、括弧が閉じるまでの文字列を返す。"""
    depth = 0
    for i in range(start, min(len(code), start + limit)):
        c = code[i]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return code[start:i + 1]
    return code[start:start + limit]


def line_of(code, pos):
    return code.count("\n", 0, pos) + 1


# ---- 決まりごとの照合。どれも (行の正規表現, 決まり, 直し方, WARN か) か、関数で書く
PY_RULES = [
    (r"\bAES\.MODE_ECB\b|\bmodes\.ECB\s*\(", "モード", "ECB は同じ塊が同じ暗号文になる。AESGCM（認証つき暗号）にする", False),
    (r"\bAES\.MODE_CBC\b|\bmodes\.CBC\s*\(", "モード", "CBC は MAC と組むときだけ。AESGCM にするか、MAC を組んだ理由を設計書の暗号の表に書く", True),
    (r"\bverify\s*=\s*False\b|\bssl\s*=\s*False\b", "証明書", "証明書の検証を切っている。verify の False の指定を消し、社内の CA なら verify に CA の束のパスを渡す", False),
    (r"_create_unverified_context\s*\(|\bcheck_hostname\s*=\s*False\b|\bCERT_NONE\b", "証明書",
     "証明書の検証を切っている。ssl.create_default_context() を使い、CERT_REQUIRED と check_hostname を保つ", False),
    (r"\bAES\.new\s*\([^,()]+,\s*AES\.MODE_\w+\s*,\s*b?[\"']", "nonce", "IV か nonce が直書き。os.urandom(12) などで暗号化のたびに作り、暗号文と一緒に持つ", False),
    (r"\bmodes\.(GCM|CBC|CTR|CFB|OFB)\s*\(\s*(b[\"']|bytes\s*\(\s*\d)", "nonce", "IV か nonce が直書き。os.urandom で暗号化のたびに作る", False),
    (r"\b(nonce|iv|IV)\s*=\s*(b[\"']|bytes\s*\(\s*\d|b?[\"'][0-9a-fA-F]{8,}[\"'])", "nonce",
     "nonce が直書き。鍵ごとに 1 回だけの値を os.urandom(12) で作る", False),
    (r"\b\w+_(nonce|iv)\s*=\s*(b[\"']|bytes\s*\(\s*\d)", "nonce", "nonce が直書き。鍵ごとに 1 回だけの値を os.urandom(12) で作る", False),
    (r"\bRSA\.generate\s*\(\s*(\d+)", "RSA", None, False),
    (r"\bCipher\s+import\b.*\bPKCS1_v1_5\b|\bPKCS1_v1_5\.new\s*\(", "RSA", "RSA の暗号化に PKCS#1 v1.5 を使っている。PKCS1_OAEP にする", False),
]
JS_RULES = [
    (r"[\"'`]\s*aes-\d+-ecb\s*[\"'`]|\bAES-ECB\b", "モード", "ECB は同じ塊が同じ暗号文になる。aes-256-gcm（認証つき暗号）にする", False),
    (r"[\"'`]\s*aes-\d+-cbc\s*[\"'`]|[\"']AES-CBC[\"']", "モード", "CBC は MAC と組むときだけ。aes-256-gcm にするか、MAC を組んだ理由を設計書の暗号の表に書く", True),
    (r"\brejectUnauthorized\s*:\s*false\b|\bstrictSSL\s*:\s*false\b", "証明書", "証明書の検証を切っている。rejectUnauthorized: false を消し、社内の CA なら ca に束を渡す", False),
    (r"NODE_TLS_REJECT_UNAUTHORIZED[^\n]*[\"'`]?0", "証明書", "証明書の検証を全体で切っている。NODE_TLS_REJECT_UNAUTHORIZED を設定しない", False),
    (r"\bcheckServerIdentity\s*:\s*\([^)]*\)\s*=>\s*(undefined|null|\{\s*\})", "証明書", "ホスト名の照合を切っている。checkServerIdentity を消す", False),
    (r"createCipheriv\s*\([^,]+,[^,]+,\s*(Buffer\.(from|alloc)\s*\(\s*([\"'`\d]|\[)|[\"'`]|new Uint8Array\s*\(\s*(\d|\[))", "nonce",
     "IV か nonce が直書き。crypto.randomBytes(12) で暗号化のたびに作る", False),
    (r"\b(nonce|iv|IV|counter)\s*[:=]\s*(Buffer\.(from|alloc)\s*\(\s*([\"'`\d]|\[)|[\"'`][0-9a-fA-F]{8,}|new Uint8Array\s*\(\s*(\d|\[))", "nonce",
     "nonce が直書き。crypto.randomBytes(12) か crypto.getRandomValues(new Uint8Array(12)) で作る", False),
    (r"\b\w+(Nonce|Iv)\s*=\s*(Buffer\.(from|alloc)\s*\(\s*([\"'`\d]|\[)|new Uint8Array\s*\(\s*(\d|\[))", "nonce",
     "nonce が直書き。crypto.randomBytes(12) で作る", False),
    (r"\bRSA_PKCS1_PADDING\b|[\"']RSAES-PKCS1-v1_5[\"']", "RSA", "RSA の暗号化に PKCS#1 v1.5 を使っている。OAEP（RSA_PKCS1_OAEP_PADDING か RSA-OAEP）にする", False),
    (r"\bMath\.random\s*\(\s*\)\s*\.toString\s*\(\s*36\s*\)", "乱数", "Math.random は予測できる。crypto.randomBytes(32).toString(\"base64url\") にする", False),
]


def rsa_bits_fail(bits):
    return f"RSA の鍵が {bits} ビット。{MIN_RSA} ビット以上にする。新しく作るなら署名は ML-DSA か Ed25519、鍵の受け渡しは ML-KEM にする"


def check_py(code_lines, code):
    out = []
    for no, s in enumerate(code_lines, 1):
        if not s.strip():
            continue
        for rx, rule, fix, warn in PY_RULES:
            m = re.search(rx, s)
            if not m:
                continue
            if rule == "RSA" and fix is None:
                bits = int(m.group(1))
                if bits < MIN_RSA:
                    out.append(Finding(no, rule, rsa_bits_fail(bits)))
                continue
            out.append(Finding(no, rule, fix, warn))
        m = re.search(r"\bkey_size\s*=\s*(\d+)", s)
        if m and int(m.group(1)) < MIN_RSA and re.search(r"\brsa\b", s, re.I):
            out.append(Finding(no, "RSA", rsa_bits_fail(int(m.group(1)))))
        if re.search(r"\bPKCS1v15\s*\(", s):
            near = " ".join(code_lines[max(0, no - 4):no + 1])
            if re.search(r"\b(en|de)crypt\s*\(", near):
                out.append(Finding(no, "RSA", "RSA の暗号化に PKCS#1 v1.5 を使っている。padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), ...) にする"))
        # ハッシュ: MD5 と SHA-1。パスワードに速いハッシュを使うなら、パスワードの決まりで落とす
        weak = re.search(r"\bhashlib\.(md5|sha1)\s*\(|\bhashlib\.new\s*\(\s*[\"'](md5|sha1)[\"']|\b(MD5|SHA1)\.new\s*\(|\bhashes\.(MD5|SHA1)\s*\(|"
                         r"\bdigestmod\s*=\s*[\"']?(hashlib\.)?(md5|sha1)\b|\bhmac\.new\s*\([^)]*\bhashlib\.(md5|sha1)\b", s, re.I)
        fast = re.search(r"\bhashlib\.(md5|sha1|sha224|sha256|sha384|sha512|sha3_\d+|blake2[bs])\s*\(|\bhashlib\.new\s*\(", s)
        if (weak or fast) and PASSWORD.search(s):
            out.append(Finding(no, "パスワード", "パスワードを速いハッシュにかけている。保存の決まりは skills/security/references/auth-and-session.md（Argon2id など）"))
        elif weak and "usedforsecurity=False" not in s.replace(" ", ""):
            out.append(Finding(no, "ハッシュ", "MD5 と SHA-1 は改ざんの検出と署名に使えない。SHA-256 か HMAC-SHA256 にする。暗号でない用途なら「# 暗号ではない: 理由」を書く"))
        # 乱数: random の関数の近くに鍵やトークンの語がある
        if re.search(r"\brandom\.(random|randint|randrange|choice|choices|getrandbits|randbytes|sample|uniform|seed)\s*\(", s):
            near = " ".join(code_lines[max(0, no - 3):no + 2])
            if KEYWORDS.search(near):
                out.append(Finding(no, "乱数", "鍵とトークンを random で作っている。secrets.token_urlsafe(32) か secrets.token_bytes(32) にする"))
        out.extend(compare(no, s, "hmac.compare_digest(a, b)", " ".join(code_lines[max(0, no - 4):no - 1])))
        # AESGCM などの encrypt の第 1 引数（nonce）が直書き
        if re.search(r"\.encrypt\s*\(\s*(b[\"']|bytes\s*\(\s*\d)[^)]*,", s) and re.search(r"AESGCM|ChaCha20Poly1305|AESCCM|AESOCB3", code):
            out.append(Finding(no, "nonce", "nonce が直書き。os.urandom(12) で暗号化のたびに作り、暗号文と一緒に持つ"))
    for m in re.finditer(r"\bjwt\.decode\s*\(", code):
        call = call_text(code, m.end() - 1)
        no = line_of(code, m.start())
        out.extend(jwt_issues(no, call, "algorithms=[\"RS256\"]"))
    return out


def check_js(code_lines, code):
    out = []
    for no, s in enumerate(code_lines, 1):
        if not s.strip():
            continue
        for rx, rule, fix, warn in JS_RULES:
            if re.search(rx, s):
                out.append(Finding(no, rule, fix, warn))
        m = re.search(r"\bmodulusLength\s*:\s*(\d+)", s)
        if m and int(m.group(1)) < MIN_RSA:
            out.append(Finding(no, "RSA", rsa_bits_fail(int(m.group(1)))))
        weak = re.search(r"\bcreate(Hash|Hmac)\s*\(\s*[\"'`](md5|sha1|sha-1)[\"'`]|\bsubtle\.digest\s*\(\s*[\"'`]SHA-1[\"'`]|"
                         r"\brequire\s*\(\s*[\"']md5[\"']\s*\)|\bfrom\s+[\"']md5[\"']", s, re.I)
        fast = re.search(r"\bcreateHash\s*\(", s)
        if (weak or fast) and PASSWORD.search(s):
            out.append(Finding(no, "パスワード", "パスワードを速いハッシュにかけている。保存の決まりは skills/security/references/auth-and-session.md（Argon2id など）"))
        elif weak:
            out.append(Finding(no, "ハッシュ", "MD5 と SHA-1 は改ざんの検出と署名に使えない。SHA-256 か HMAC-SHA256 にする。暗号でない用途なら「// 暗号ではない: 理由」を書く"))
        if re.search(r"\bMath\.random\s*\(", s) and not re.search(r"\.toString\s*\(\s*36\s*\)", s):
            near = " ".join(code_lines[max(0, no - 3):no + 2])
            if KEYWORDS.search(near):
                out.append(Finding(no, "乱数", "鍵とトークンを Math.random で作っている。crypto.randomBytes(32) か crypto.getRandomValues にする"))
        out.extend(compare(no, s, "crypto.timingSafeEqual(a, b)", " ".join(code_lines[max(0, no - 4):no - 1])))
    for m in re.finditer(r"\b(jwt\.verify|jwtVerify)\s*\(", code):
        call = call_text(code, m.end() - 1)
        out.extend(jwt_issues(line_of(code, m.start()), call, "{ algorithms: [\"RS256\"] }"))
    return out


SH_RULES = [
    (r"\bopenssl\s+(md5|sha1)\b|\bopenssl\s+dgst\b[^|;&]*\s-(md5|sha1)\b", "ハッシュ",
     "MD5 と SHA-1 は改ざんの検出と署名に使えない。openssl dgst -sha256 にする。暗号でない用途なら「# 暗号ではない: 理由」を書く", False),
    (r"\bopenssl\s+passwd\b", "パスワード", "openssl passwd の形式は速い。保存の決まりは skills/security/references/auth-and-session.md（Argon2id など）", False),
    (r"\bopenssl\s+enc\b[^|;&]*-\w+-ecb\b", "モード", "ECB は同じ塊が同じ暗号文になる。認証つき暗号を持つライブラリで暗号化する", False),
    (r"\bopenssl\s+enc\b[^|;&]*-\w+-cbc\b", "モード", "openssl enc の CBC には改ざんの検出が無い。MAC を組むか、認証つき暗号を持つ道具にする", True),
    (r"\bopenssl\s+enc\b[^|;&]*\s-iv\s+[0-9a-fA-F]{8,}", "nonce", "IV が直書き。openssl rand -hex 16 で暗号化のたびに作る", False),
    (r"\bcurl\b[^|;&]*\s(-k|--insecure)\b|\bwget\b[^|;&]*--no-check-certificate", "証明書",
     "証明書の検証を切っている。-k を消し、社内の CA なら --cacert <CA の束> を渡す", False),
    (r"NODE_TLS_REJECT_UNAUTHORIZED=[\"']?0", "証明書", "証明書の検証を全体で切っている。NODE_TLS_REJECT_UNAUTHORIZED を設定しない", False),
]


def check_sh(code_lines, code):
    out = []
    for no, s in enumerate(code_lines, 1):
        if not s.strip():
            continue
        for rx, rule, fix, warn in SH_RULES:
            if re.search(rx, s):
                out.append(Finding(no, rule, fix, warn))
        m = re.search(r"\bopenssl\s+genrsa\b(.*)", s)
        if m:
            nums = [int(x) for x in re.findall(r"(?<![-\w])(\d{3,5})\b", m.group(1))]
            bits = nums[-1] if nums else 2048
            if bits < MIN_RSA:
                why = rsa_bits_fail(bits) if nums else f"ビット数が無いと 2048 ビットになる。{MIN_RSA} 以上を書くか、openssl genpkey -algorithm ed25519 にする"
                out.append(Finding(no, "RSA", why))
        for m in re.finditer(r"\brsa:(\d+)\b|\brsa_keygen_bits:(\d+)\b", s):
            bits = int(m.group(1) or m.group(2))
            if bits < MIN_RSA:
                out.append(Finding(no, "RSA", rsa_bits_fail(bits)))
        if re.search(r"\bopenssl\s+rsautl\b", s) and "-encrypt" in s and "-oaep" not in s:
            out.append(Finding(no, "RSA", "rsautl -encrypt の既定は PKCS#1 v1.5。openssl pkeyutl -encrypt -pkeyopt rsa_padding_mode:oaep にする"))
        if re.search(r"\bopenssl\s+pkeyutl\b", s) and "-encrypt" in s and "rsa_padding_mode:oaep" not in s:
            out.append(Finding(no, "RSA", "RSA の鍵なら既定は PKCS#1 v1.5。-pkeyopt rsa_padding_mode:oaep を付ける"))
    return out


STRING = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|`[^`]*`')
MAC_WORD = re.compile(r"\bhmac\b|signature|\bsig\b|_sig\b|Sig\b|\bmac\b|\bmac_|Mac\b", re.I)
MAC_MADE = re.compile(r"\bhmac\.(new|digest)\s*\(|\bcreateHmac\s*\(")


def compare(no, s, fix, before=""):
    """MAC と署名を == で比べている行。文字列の中の語は見ない。鍵の無いハッシュの照合（ファイルの指紋）は落とさない。"""
    s = STRING.sub('""', s)
    if not re.search(r"(?<![=!<>])(===|!==|==|!=)(?!=)", s):
        return []
    if "compare_digest" in s or "timingSafeEqual" in s or "FixedTimeEquals" in s:
        return []
    if not (MAC_WORD.search(s) or MAC_MADE.search(before)):
        return []
    if re.search(r"(===|!==|==|!=)\s*(None|null|undefined|True|False|true|false|\d+|\"\"|'')\s*($|[):;,\]&|])", s):
        return []
    if re.search(r"\b(len|typeof)\b|\.length\b", s):
        return []
    return [Finding(no, "比較", f"署名か MAC を == で比べている。{fix} にする")]


def jwt_issues(no, call, fix):
    out = []
    if re.search(r"[\"']verify_signature[\"']\s*:\s*False|\bverify\s*=\s*False", call):
        out.append(Finding(no, "JWT", "JWT の署名の検証を切っている。verify_signature を消し、受け付ける alg を固定する"))
    if re.search(r"algorithms\s*[:=]\s*\[[^\]]*[\"']none[\"']", call, re.I):
        out.append(Finding(no, "JWT", "alg の none を受け付けている。none を外し、使う 1 つの alg に固定する"))
    elif not re.search(r"\balgorithms\b", call):
        out.append(Finding(no, "JWT", f"受け付ける alg を固定していない。{fix} を渡す"))
    return out


# ---- 量子への備え（決まり 13 と 16）。鍵交換の群の指定の書き方は、確かめた物だけを並べる
OLD_PQ = re.compile(r"kyber[_-]?(512|768|1024)", re.I)
OLD_PQ_FIX = "標準になる前の Kyber の名前の方式。TLS は X25519MLKEM768、それ以外は ML-KEM-768（FIPS 203）に変える"
ML_KEM_GROUP = re.compile(r"MLKEM\d+$", re.I)
DEFAULT_GROUPS = {"auto", "default"}  # 中身が OpenSSL の版で変わる。確かめられないので鳴らさない
GROUP_SETTINGS = {
    "conf": [(r"\bssl_ecdh_curve\s+([^;#]+)", "ssl_ecdh_curve"),
             (r"\bssl_conf_command\s+(?:Groups|Curves)\s+([^;#]+)", "ssl_conf_command Groups"),
             (r"\bSSLOpenSSLConfCmd\s+(?:Groups|Curves)\s+(\S+)", "SSLOpenSSLConfCmd Groups"),
             (r"^\s*(?:Groups|Curves)\s*=\s*(\S+)", "OpenSSL の Groups")],
    "js": [(r"\becdhCurve\s*[:=]\s*[\"'`]([^\"'`]*)[\"'`]", "ecdhCurve")],
}
GO_CURVES = re.compile(r"\bCurvePreferences\s*[:=]\s*\[\]tls\.CurveID\s*\{([^}]*)\}")


def group_issue(no: int, setting: str, value: str) -> list:
    """鍵交換の群の並びに ML-KEM の組が無いか、先頭に無いときに WARN を 1 つ返す。"""
    names = [t.lstrip("*?-").split(".")[-1] for t in re.split(r"[\s:,/]+", value) if t.strip("*?-")]
    if not names or any(n.lower() in DEFAULT_GROUPS for n in names):
        return []
    if not any(ML_KEM_GROUP.search(n) for n in names):
        return [Finding(no, "鍵交換", f"{setting} に X25519MLKEM768 が無い。先頭に足す（ハイブリッドの鍵交換）", True)]
    if not ML_KEM_GROUP.search(names[0]):
        return [Finding(no, "鍵交換", f"{setting} の先頭が {names[0]}。X25519MLKEM768 を先頭に置く", True)]
    return []


def pq_issues(lang: str, code_lines: list, code: str) -> list:
    out = [Finding(no, "古い方式", OLD_PQ_FIX) for no, s in enumerate(code_lines, 1) if OLD_PQ.search(s)]
    settings = [(no, setting, m.group(1)) for rx, setting in GROUP_SETTINGS.get(lang, [])
                for no, s in enumerate(code_lines, 1) for m in [re.search(rx, s)] if m]
    if lang == "go":
        settings += [(line_of(code, m.start()), "CurvePreferences", m.group(1)) for m in GO_CURVES.finditer(code)]
    for no, setting, value in settings:
        out.extend(group_issue(no, setting, value))
    return out


def no_rules(code_lines: list, code: str) -> list:
    return []


# ---- C#。字句は cs_common に任せ、文字列を残した行（code_lines）と、文字列の中身も空にした行（bare）の 2 つで見る
CS_RULES = [  # bare の行に掛ける
    (r"\bCipherMode\s*\.\s*ECB\b|\.(?:Encrypt|Decrypt)Ecb\s*\(", "モード", "ECB は同じ塊が同じ暗号文になる。AesGcm（認証つき暗号）にする", False),
    (r"\bCipherMode\s*\.\s*CBC\b|\.(?:Encrypt|Decrypt)Cbc\s*\(", "モード", "CBC は MAC と組むときだけ。AesGcm にするか、MAC を組んだ理由を設計書の暗号の表に書く", True),
    (r"\b(?:DES|TripleDES|RC2)\s*\.\s*Create\s*\(|\bnew\s+(?:DES|TripleDES|RC2)CryptoServiceProvider\s*\(", "モード",
     "DES・TripleDES・RC2 は古い共通鍵の方式で、改ざんも見抜けない。AesGcm（認証つき暗号）にする", False),
    (r"\bDangerousAcceptAnyServerCertificateValidator\b", "証明書",
     "どの証明書も受け入れている。DangerousAcceptAnyServerCertificateValidator を消し、社内の CA なら信頼する CA を足す", False),
    (r"\b(?:ValidateIssuerSigningKey|ValidateLifetime|RequireSignedTokens)\s*=\s*false\b", "JWT",
     "JWT の署名か期限の検証を切っている。ValidateIssuerSigningKey・ValidateLifetime・RequireSignedTokens は true にする", False),
    (r"\bRSAEncryptionPadding\s*\.\s*Pkcs1\b", "RSA", "RSA の暗号化に PKCS#1 v1.5 を使っている。RSAEncryptionPadding.OaepSHA256 にする", False),
    (r"\.IV\s*=\s*(?:new\s+byte\s*\[\s*\d*\s*\]\s*(?:\{|;|$)|Encoding\s*\.\s*\w+\s*\.\s*GetBytes\s*\(\s*\"|Convert\s*\.\s*FromHexString\s*\(\s*\")",
     "nonce", "IV が直書きか 0 のまま。RandomNumberGenerator.GetBytes(16) で暗号化のたびに作る", False),
    (r"\b(?:iv|nonce|IV|Nonce|\w+(?:Iv|Nonce))\s*=\s*(?:new\s+byte\s*\[\s*\]\s*\{|\{|Encoding\s*\.\s*\w+\s*\.\s*GetBytes\s*\(\s*\"|"
     r"Convert\s*\.\s*FromHexString\s*\(\s*\")", "nonce", "nonce が直書き。RandomNumberGenerator.GetBytes(12) で暗号化のたびに作る", False),
]
CS_WEAK_HASH = re.compile(r"\b(?:MD5|SHA1|HMACMD5|HMACSHA1)\s*\.\s*(?:Create|HashData|HashDataAsync|TryHashData)\s*\(|"
                          r"\bnew\s+(?:MD5CryptoServiceProvider|MD5Cng|SHA1CryptoServiceProvider|SHA1Managed|SHA1Cng|HMACMD5|HMACSHA1)\s*\(|"
                          r"\bHashAlgorithmName\s*\.\s*(?:MD5|SHA1)\b")
CS_FAST_HASH = re.compile(r"\b(?:MD5|SHA1|SHA256|SHA384|SHA512|SHA3_256|SHA3_384|SHA3_512)\s*\.\s*(?:Create|HashData)\s*\(|"
                          r"\.ComputeHash\s*\(|\bnew\s+SHA(?:256|384|512)Managed\s*\(")
CS_BY_NAME = re.compile(r"\b(?:HashAlgorithm|CryptoConfig|HMAC|KeyedHashAlgorithm|SymmetricAlgorithm)\s*\.\s*(?:Create|CreateFromName)\s*\(\s*"
                        r"\"(?:System\.Security\.Cryptography\.)?(MD5|SHA1|HMACMD5|HMACSHA1|DES|TripleDES|3DES|RC2)\"")
CS_RANDOM = re.compile(r"\bnew\s+(?:System\.)?Random\s*\(|\bRandom\s*\.\s*Shared\b")
CS_RSA_BITS = re.compile(r"\bnew\s+RSA(?:CryptoServiceProvider|Cng|OpenSsl)\s*\(\s*(\d+)|\bRSA\s*\.\s*Create\s*\(\s*(\d+)")
CS_CALLBACK = re.compile(r"\b(?:ServerCertificateCustomValidationCallback|RemoteCertificateValidationCallback|ServerCertificateValidationCallback)\b")
CS_ALWAYS_TRUE = re.compile(r"^\s*(?:\+?=|\()\s*(?:new\s+\w+\s*\(\s*)?(?:\(?[^()]*\)?\s*=>\s*(?:true\b|\{\s*return\s+true\s*;\s*\})|"
                            r"delegate\s*(?:\([^()]*\))?\s*\{\s*return\s+true\s*;\s*\})")
CS_GLOBAL_CALLBACK = re.compile(r"\bServicePointManager\s*\.\s*ServerCertificateValidationCallback\s*\+?=")
CALLBACK_SPAN = 400  # 呼び戻しの名前の後ろで、常に true を返す形を探す字数
CERT_TRUE_FIX = "証明書の検証の呼び戻しが常に true を返し、どの証明書も通す。呼び戻しを消し、社内の CA なら信頼する CA を足す"


def cs_views(text: str) -> tuple:
    """(字句, 文字列を残してコメントだけを空にした行, 文字列の中身も空にした行)。行の数と長さは元のまま。"""
    lexed = cs_common.lex(text)
    chars = list(lexed.code)
    for lit in lexed.literals:
        chars[lit.start:lit.end] = text[lit.start:lit.end]
    return lexed, "".join(chars).split("\n"), lexed.code.split("\n")


def cs_annotated(lexed, no: int) -> bool:
    """「// 暗号ではない: 理由」が、その行のコメントか、すぐ上のコメントだけの行にあるか。文字列の中の語は数えない。"""
    if ANNOT_BODY.search(lexed.comments.get(no, "")):
        return True
    above = no - 1
    while above in lexed.comment_only:
        if ANNOT_BODY.search(lexed.comments[above]):
            return True
        above -= 1
    return False


ANNOT_BODY = re.compile(r"暗号ではない\s*[:：]\s*\S")


def cs_cert_issues(bare_code: str) -> list:
    out = []
    for m in CS_CALLBACK.finditer(bare_code):
        if CS_ALWAYS_TRUE.search(bare_code[m.end():m.end() + CALLBACK_SPAN]):
            out.append(Finding(line_of(bare_code, m.start()), "証明書", CERT_TRUE_FIX))
    for m in re.finditer(r"\bnew\s+SslStream\s*\(", bare_code):
        if re.search(r"=>\s*true\b|return\s+true\s*;", call_text(bare_code, m.end() - 1)):
            out.append(Finding(line_of(bare_code, m.start()), "証明書", CERT_TRUE_FIX))
    failed = {f.line for f in out}
    for m in CS_GLOBAL_CALLBACK.finditer(bare_code):
        no = line_of(bare_code, m.start())
        if no not in failed:
            out.append(Finding(no, "証明書", "ServicePointManager で、全部の通信の証明書の検証を書き換えている。HttpClientHandler ごとの設定にし、"
                               "通す条件を試験で確かめる", True))
    return out


CS_TIMING_FIX = "CryptographicOperations.FixedTimeEquals(a, b)"
CS_WEAK_NAMES = ("MD5", "SHA1", "HMACMD5", "HMACSHA1")


def cs_hash_issues(no: int, s: str, code_line: str) -> list:
    """MD5 と SHA-1（型の名前か、文字列で選ぶ形）、文字列で選ぶ DES の仲間、パスワードの速いハッシュ。"""
    named = CS_BY_NAME.search(code_line)
    weak = CS_WEAK_HASH.search(s) or (named and named.group(1) in CS_WEAK_NAMES)
    out = []
    if named and not weak:
        out.append(Finding(no, "モード", "DES・TripleDES・RC2 は古い共通鍵の方式で、改ざんも見抜けない。AesGcm（認証つき暗号）にする"))
    if (weak or CS_FAST_HASH.search(s)) and PASSWORD.search(s):
        out.append(Finding(no, "パスワード", "パスワードを速いハッシュにかけている。保存の決まりは skills/security/references/auth-and-session.md（Argon2id など）"))
    elif weak:
        out.append(Finding(no, "ハッシュ", "MD5 と SHA-1 は改ざんの検出と署名に使えない。SHA256 か HMACSHA256 にする。暗号でない用途なら「// 暗号ではない: 理由」を書く"))
    return out


def cs_line_issues(no: int, s: str, code_line: str, near: str) -> list:
    """1 行の決まり。s は文字列の中身を空にした行、code_line は文字列を残した行、near は前後の行。"""
    out = [Finding(no, rule, fix, warn) for rx, rule, fix, warn in CS_RULES if re.search(rx, s)]
    out += cs_hash_issues(no, s, code_line)
    if CS_RANDOM.search(s) and KEYWORDS.search(near):
        out.append(Finding(no, "乱数", "鍵とトークンを System.Random で作っている。RandomNumberGenerator.GetBytes(32) か RandomNumberGenerator.GetHexString にする"))
    bits = [int(m.group(1) or m.group(2)) for m in CS_RSA_BITS.finditer(s)]
    key_size = re.search(r"\.KeySize\s*=\s*(\d+)", s)
    if key_size and re.search(r"rsa", s, re.I):
        bits.append(int(key_size.group(1)))
    out += [Finding(no, "RSA", rsa_bits_fail(b)) for b in bits if b < MIN_RSA]
    if re.search(r"\.Encrypt\s*\(\s*new\s+byte\s*\[", s):
        out.append(Finding(no, "nonce", "nonce が 0 のまま。RandomNumberGenerator.GetBytes(12) で暗号化のたびに作る"))
    out += compare(no, s, CS_TIMING_FIX, "")
    if re.search(r"\.SequenceEqual\s*\(", s) and MAC_WORD.search(s):
        out.append(Finding(no, "比較", f"署名か MAC を SequenceEqual で比べている。{CS_TIMING_FIX} にする"))
    return out


def check_cs(code_lines: list, bare: list) -> list:
    out = []
    for no, s in enumerate(bare, 1):
        if s.strip():
            out += cs_line_issues(no, s, code_lines[no - 1], " ".join(bare[max(0, no - 3):no + 2]))
    return out + cs_cert_issues("\n".join(bare))


CHECKERS = {"py": check_py, "js": check_js, "sh": check_sh, "conf": no_rules, "go": no_rules}


def annotated_raw(raw: list, no: int) -> bool:
    here = raw[no - 1]
    prev = raw[no - 2] if no >= 2 else ""
    return bool(ANNOT.search(here) or (ANNOT.search(prev) and prev.strip().startswith(("#", "//"))))


def candidates(lang: str, text: str) -> tuple:
    """(決まりの候補の並び, 注釈で通すかを決める関数)。C# は字句で読み、ほかは行の注釈を外して読む。"""
    raw = text.split("\n")
    if lang == "cs":
        lexed, code_lines, bare = cs_views(text)
        code = "\n".join(code_lines)
        return check_cs(code_lines, bare) + pq_issues(lang, code_lines, code), lambda no: cs_annotated(lexed, no)
    code_lines = [strip_comment(line, lang) for line in raw]
    code = "\n".join(code_lines)
    return CHECKERS[lang](code_lines, code) + pq_issues(lang, code_lines, code), lambda no: annotated_raw(raw, no)


def analyze(path, lang, text, only=None):
    """ファイルの全部を読み、only（行番号の集合）にある行の発見だけを返す。"""
    found = []
    items, annotated = candidates(lang, text)
    for f in items:
        if only is not None and f.line not in only:
            continue
        if f.rule in EXEMPT_RULES and annotated(f.line):
            continue
        key = (f.line, f.rule, f.text)
        if key not in {(x.line, x.rule, x.text) for x in found}:
            found.append(f)
    return found


# ---- 対象の集め方
def git(args, cwd=None):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


def walk(paths):
    for p in paths:
        p = pathlib.Path(p)
        if p.is_dir():
            for root, dirs, files in os.walk(p):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                for name in sorted(files):
                    yield pathlib.Path(root) / name
        elif p.is_file():
            yield p


def targets_all(paths):
    if paths:
        return list(walk(paths))
    rc, out, _ = git(["ls-files", "--cached", "--others", "--exclude-standard"])
    if rc == 0:
        return [pathlib.Path(x) for x in out.splitlines() if x and pathlib.Path(x).is_file()]
    return list(walk(["."]))


def targets_diff(base, paths):
    """(パス, 足した行の集合) の並びを返す。分岐点から作業ツリーまでの差分と、追っていない新しいファイル。"""
    rc, top, err = git(["rev-parse", "--show-toplevel"])
    if rc != 0:
        raise SystemExit("crypto-check: git の作業ツリーの外です。--all を付けて全体を見てください")
    top = pathlib.Path(top.strip())
    ref = base
    if git(["rev-parse", "--verify", "--quiet", ref + "^{commit}"])[0] != 0:
        alt = "origin/" + base
        if git(["rev-parse", "--verify", "--quiet", alt + "^{commit}"])[0] != 0:
            raise SystemExit(f"crypto-check: 比べる先のブランチ {base} がありません。--base <ブランチ> か --all を付けてください")
        ref = alt
    rc, mb, _ = git(["merge-base", ref, "HEAD"])
    start = mb.strip() if rc == 0 and mb.strip() else ref
    spec = ["--", *paths] if paths else []
    rc, out, err = git(["diff", "--unified=0", "--no-color", "--no-ext-diff", "--no-renames", start, *spec])
    if rc != 0:
        raise SystemExit(f"crypto-check: git diff が失敗しました: {err.strip()}")
    added, cur = {}, None
    for line in out.splitlines():
        if line.startswith("+++ "):
            name = line[4:]
            cur = None if name == "/dev/null" else name[2:] if name.startswith("b/") else name
            if cur is not None:
                added.setdefault(cur, set())
        elif line.startswith("@@") and cur is not None:
            m = re.match(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@", line)
            if m:
                first, count = int(m.group(1)), int(m.group(2) or "1")
                added[cur].update(range(first, first + count))
    rc, out, _ = git(["ls-files", "--others", "--exclude-standard", "--full-name", *spec])
    for name in out.splitlines() if rc == 0 else []:
        p = top / name
        if p.is_file():
            try:
                n = len(p.read_text(encoding="utf-8", errors="replace").split("\n"))
            except OSError:
                continue
            added[name] = set(range(1, n + 1))
    cwd = pathlib.Path.cwd()
    result = []
    for name, lines in sorted(added.items()):
        if not lines:
            continue
        p = top / name
        try:
            shown = p.relative_to(cwd)
        except ValueError:
            shown = p
        result.append((p, shown, lines))
    return result


def run_code(mode, base, paths):
    items = []
    if mode == "all":
        for p in targets_all(paths):
            items.append((p, p, None))
    else:
        items = targets_diff(base, paths)
    fails = warns = files = lines = 0
    for p, shown, only in items:
        lang = lang_of(p)
        if lang is None or any(part in SKIP_DIRS for part in pathlib.Path(p).parts):
            continue
        if lang == "cs" and cs_common is None:
            print(f"WARN {shown}:1 [字句] skills/csharp/scripts/cs_common.py が無いので、C# のファイルを見ていない")
            warns += 1
            continue
        try:
            text = pathlib.Path(p).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        files += 1
        lines += len(only) if only is not None else len(text.split("\n"))
        for f in sorted(analyze(p, lang, text, only), key=lambda x: (x.line, x.rule)):
            tag = "WARN" if f.warn else "FAIL"
            print(f"{tag} {shown}:{f.line} [{f.rule}] {f.text}")
            if f.warn:
                warns += 1
            else:
                fails += 1
    what = "見た行" if mode == "all" else "見た足した行"
    print(f"RESULT: {'FAIL' if fails else 'PASS'} crypto-check (FAIL {fails}、WARN {warns}、見たファイル {files}、{what} {lines})")
    return 1 if fails else 0


# ---- 設計書の暗号の表
TABLE_COLS = ("守る物", "方式", "鍵の置き場", "入れ替え", "漏れたときの作り直し")
WEAK_ALGO = re.compile(r"\bMD5\b|\bSHA-?1\b|\bECB\b|\bDES\b|\b3DES\b|\bRC4\b|PKCS#1 v1\.5", re.I)
PERIOD = re.compile(r"\d+\s*(日|か月|ヶ月|週|年|時間)|毎(日|週|月|年)|使うたび|1 回ごと")


PQ_COLS = ("守る年数", "量子への備え")
PLACEHOLDER = re.compile(r"<[^<>]{1,60}>")
# 量子計算機で破れる公開鍵の方式（NIST IR 8547 の表 2 と表 4）と、その印になる語。英字の続きの中では拾わない
PUBLIC_KEY = re.compile(r"(?<![A-Za-z])(RSA|ECDSA|EdDSA|Ed25519|Ed448|X25519|X448|ECDHE?|DH|ECIES|HPKE|TLS|JWT|[ERP]S256)(?![A-Za-z])|"
                        r"証明書|公開鍵|鍵の交換|鍵交換|鍵の受け渡し")
KEY_EXCHANGE = re.compile(r"(?<![A-Za-z])(X25519|X448|ECDHE?|DH|ECIES|HPKE|TLS|OAEP)(?![A-Za-z])|鍵の交換|鍵交換|鍵の受け渡し")
PQ_TARGET = re.compile(r"ML-?KEM|ML-?DSA|SLH-?DSA|(?<![A-Za-z])(LMS|XMSS)(?![A-Za-z])", re.I)
ML_KEM = re.compile(r"ML-?KEM", re.I)
DEADLINE = re.compile(r"20\d\d\s*年|移した|移し済み")
LIFETIME = re.compile(r"\d+\s*(年|か月|ヶ月|週|日|時間|分)")
YEARS = re.compile(r"(\d+)\s*年")
LONG_YEARS = 10  # 決まり 15: これを超えて守る行は、鍵の受け渡しを先に移す


def find_table(lines: list) -> tuple:
    """暗号の表の (見出しの行, 見出しのセル, [(行, セル)…]) を返す。見出しは前の 5 列がそろった行。"""
    head_no, header, rows = 0, None, []
    for no, line in enumerate(lines, 1):
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else None
        if cells is None and header is not None and rows:
            break
        if cells is None or all(re.fullmatch(r":?-+:?", c) for c in cells):
            continue
        if header is None and all(col in cells for col in TABLE_COLS):
            head_no, header = no, cells
        elif header is not None:
            rows.append((no, cells))
    return head_no, header, rows


def base_row_issues(no: int, row: dict, cols: tuple) -> list:
    items = []
    for col in cols:
        v = row.get(col, "")
        if not v or v in ("-", "—", "未定"):
            items.append((no, "暗号の表", f"「{col}」が空。決めて書く", False))
        elif PLACEHOLDER.search(v):
            items.append((no, "穴埋め", f"「{col}」に雛形の欄が残っている: {v}", False))
    if WEAK_ALGO.search(row.get("方式", "")):
        items.append((no, "方式", f"方式に使わない方式がある: {row.get('方式')}。references/choosing-algorithms.md の表から選ぶ", False))
    rot = row.get("入れ替え", "")
    if rot and not PLACEHOLDER.search(rot) and not PERIOD.search(rot):
        items.append((no, "入れ替え", f"入れ替えの周期が無い: {rot}。「90 日ごと」のように書く", False))
    key = row.get("鍵の置き場", "")
    if re.search(r"コード|ソース|\.env\b|設定のファイル|リポジトリ", key) and not re.search(r"書かない|置かない", key):
        items.append((no, "鍵の置き場", f"鍵をコードか設定のファイルに置いている: {key}。KMS か秘密の置き場にする", False))
    return items


def pq_row_issues(no: int, row: dict) -> list:
    """決まり 12 と 15。守る年数の形、公開鍵の行の移す先と期限、10 年を超える行の鍵の受け渡し。"""
    algo, years, plan = row.get("方式", ""), row.get("守る年数", ""), row.get("量子への備え", "")
    if any(PLACEHOLDER.search(v) for v in (algo, years, plan)) or not years or not plan:
        return []
    items = []
    if not LIFETIME.search(years):
        items.append((no, "守る年数", f"守る年数が数で無い: {years}。「通信の中身は 10 年」のように書く", False))
    if PUBLIC_KEY.search(algo) and not (PQ_TARGET.search(plan) and DEADLINE.search(plan)):
        items.append((no, "量子への備え", "公開鍵を使う行に、移す先（ML-KEM・ML-DSA・SLH-DSA）と期限（2030 年まで など）が無い", False))
    longest = max((int(y) for y in YEARS.findall(years)), default=0)
    if longest > LONG_YEARS and KEY_EXCHANGE.search(algo) and not ML_KEM.search(algo + plan):
        items.append((no, "守る年数", f"{longest} 年守る行の鍵の受け渡しが今の方式のまま。先に ML-KEM（X25519MLKEM768）へ移す", False))
    return items


def table_items(path: pathlib.Path) -> list:
    """(行, 決まり, 中身, WARN か) の並びを返す。"""
    head_no, header, rows = find_table(pathlib.Path(path).read_text(encoding="utf-8").split("\n"))
    if header is None:
        return [(1, "暗号の表", f"列が {len(TABLE_COLS)} つそろった表が無い。列は {'・'.join(TABLE_COLS + PQ_COLS)}", False)]
    if not rows:
        return [(head_no, "暗号の表", "表に行が無い。守る物ごとに 1 行書く", False)]
    missing = [c for c in PQ_COLS if c not in header]
    items = []
    if missing:
        names = "".join(f"「{c}」" for c in missing)
        items.append((head_no, "暗号の表", f"{names}の列が無い。守る年数と、公開鍵の行の移す先と期限を書く（決まり 12）", True))
    for no, cells in rows:
        row = dict(zip(header, cells))
        items.extend(base_row_issues(no, row, TABLE_COLS + tuple(c for c in PQ_COLS if c in header)))
        if not missing:
            items.extend(pq_row_issues(no, row))
    return items


def check_table(path: pathlib.Path) -> list:
    items = table_items(path)
    for no, rule, detail, warn in items:
        print(f"{'WARN' if warn else 'FAIL'} {path}:{no} [{rule}] {detail}")
    fails = sum(1 for *_, warn in items if not warn)
    print(f"RESULT: {'FAIL' if fails else 'PASS'} crypto-check --table {path} (FAIL {fails}、WARN {len(items) - fails})")
    return items


# ---- 自己試験
def parse_cases(text):
    """=== rule=<決まり> lang=<py|js|sh> expect=<FAIL|PASS|WARN> の見出しと、次の見出しまでのコード片の組を返す。"""
    cases, cur = [], None
    for line in text.split("\n"):
        m = re.match(r"^=== (.*)$", line)
        if m:
            attrs = dict(kv.split("=", 1) for kv in m.group(1).split())
            cur = {**attrs, "code": []}
            cases.append(cur)
        elif cur is not None:
            cur["code"].append(line)
    for c in cases:
        c["code"] = "\n".join(c["code"]).strip("\n") + "\n"
    return cases


FENCE_LANG = {"python": "py", "javascript": "js", "typescript": "js", "bash": "sh", "sh": "sh", "nginx": "conf", "go": "go",
              "csharp": "cs"}


def fences(text):
    out, cur, lang = [], [], None
    for line in text.split("\n"):
        s = line.strip()
        if s.startswith("```"):
            if lang is None and s[3:].strip() in FENCE_LANG:
                lang, cur = FENCE_LANG[s[3:].strip()], []
            elif lang is not None:
                out.append((lang, "\n".join(cur)))
                lang = None
            continue
        if lang is not None:
            cur.append(line)
    return out


def quiet(fn, *args):
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        r = fn(*args)
    return r, buf.getvalue()


NEED_FAIL = {"ハッシュ", "パスワード", "モード", "nonce", "乱数", "比較", "証明書", "JWT", "RSA", "古い方式"}
NEED_WARN = {"鍵交換"}  # WARN だけの決まり。負例は WARN で鳴れば足りる


def selftest_cases() -> tuple:
    """fixtures/cases.txt の例を回し、(よいか, 例の数, 負例で鳴った決まり) を返す。"""
    ok = True
    cases = parse_cases(CASES.read_text(encoding="utf-8"))
    hit = set()
    for i, c in enumerate(cases, 1):
        found = analyze(f"case{i}", c["lang"], c["code"])
        fails = {f.rule for f in found if not f.warn}
        warns = {f.rule for f in found if f.warn}
        want, rule = c["expect"], c["rule"]
        good = (rule in fails) if want == "FAIL" else (rule in warns and not fails) if want == "WARN" else not fails and not warns
        if good and want != "PASS":
            hit.add(rule)
        if not good:
            ok = False
            print(f"FAIL selftest 例 {i}（{rule}、期待 {want}）: FAIL {sorted(fails)} WARN {sorted(warns)}\n{c['code']}")
    if (NEED_FAIL | NEED_WARN) - hit:
        ok = False
        print(f"FAIL selftest 負例の無い決まり: {sorted((NEED_FAIL | NEED_WARN) - hit)}")
    return ok, len(cases), hit


def selftest_safe_example() -> bool:
    ok = True
    blocks = fences(SAFE_EXAMPLE.read_text(encoding="utf-8"))
    langs = {lang for lang, _ in blocks}
    if not {"py", "js", "sh", "conf", "go", "cs"} <= langs:
        ok = False
        print(f"FAIL selftest 完成例 safe-usage.md に Python・TypeScript・シェル・nginx・Go・C# のコード片がそろっていない: {sorted(langs)}")
    for lang, code in blocks:
        found = analyze("example", lang, code)
        if found:
            ok = False
            print(f"FAIL selftest 完成例のコード片が落ちた: {[(f.line, f.rule) for f in found]}\n{code}")
    return ok


def selftest_diff() -> bool:
    """差分の行だけを見ること: 分岐点より前の行は見ず、足した行と追っていない新しいファイルだけを見る。"""
    with tempfile.TemporaryDirectory() as tmp:
        d = pathlib.Path(tmp)
        g = ["-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid", "-c", "commit.gpgsign=false",
             "-c", "core.hooksPath=/dev/null", "-c", "init.defaultBranch=main"]
        old = "import hashlib\nold = hashlib.md5(data).hexdigest()\n"  # 暗号ではない: 差分の試験に書き込む負例
        (d / "old.py").write_text(old, encoding="utf-8")
        steps = [["init", "-q"], ["add", "old.py"], ["commit", "-q", "-m", "base"], ["checkout", "-q", "-b", "work"]]
        if any(subprocess.run(["git", *g, *s], cwd=d, capture_output=True).returncode != 0 for s in steps):
            print("FAIL selftest 差分の試験の git の準備が失敗した")
            return False
        (d / "old.py").write_text(old + "new = hashlib.sha1(data).hexdigest()\n", encoding="utf-8")  # 暗号ではない: 差分の試験に書き込む負例
        (d / "fresh.js").write_text("const token = Math.random().toString(36);\n", encoding="utf-8")
        (d / "nginx.conf").write_text("server {\n  ssl_ecdh_curve X25519:prime256v1;\n}\n", encoding="utf-8")
        here = os.getcwd()
        try:
            os.chdir(d)
            rc, out = quiet(run_code, "diff", "main", [])
            rc_all, out_all = quiet(run_code, "all", "main", [])
        finally:
            os.chdir(here)
    ok = True
    want = ["FAIL fresh.js:1 [乱数]", "FAIL old.py:3 [ハッシュ]"]
    got = [x for x in out.splitlines() if x.startswith("FAIL")]
    if rc != 1 or [x.split(" ", 3)[:3] for x in got] != [x.split(" ") for x in want]:
        ok = False
        print(f"FAIL selftest 差分の行だけ: 期待 {want}、実際 {got}")
    if "WARN nginx.conf:2 [鍵交換]" not in out:
        ok = False
        print(f"FAIL selftest 差分の nginx.conf の [鍵交換] が鳴らない: {out}")
    if "old.py:2 [ハッシュ]" not in out_all or rc_all != 1:
        ok = False
        print(f"FAIL selftest --all が古い行を見ていない: {out_all}")
    return ok


PQ_HEADER = "| 守る物 | 方式 | 鍵の置き場 | 入れ替え | 漏れたときの作り直し | 守る年数 | 量子への備え |\n|---|---|---|---|---|---|---|\n"
OLD_HEADER = "| 守る物 | 方式 | 鍵の置き場 | 入れ替え | 漏れたときの作り直し |\n|---|---|---|---|---|\n"
# (名前, 表, 期待の FAIL の決まり, 期待の WARN の決まり)。題材は作り物
TABLE_CASES = [
    ("10 年を超える通信が今の鍵交換のまま", PQ_HEADER + "| 契約書の送り | TLS 1.3（X25519） | 証明書は KMS | 90 日ごと | 失効させて出し直す | 15 年 | 証明書の署名は 2030 年までに ML-DSA へ |\n",
     {"守る年数"}, set()),
    ("公開鍵の行に移す先と期限が無い", PQ_HEADER + "| 札の署名 | Ed25519 | KMS | 180 日ごと | 鍵を止める | 1 時間 | 今のまま |\n",
     {"量子への備え"}, set()),
    ("守る年数が数で無い", PQ_HEADER + "| 住所の列 | AES-256-GCM | KMS | 365 日ごと | 包み直す | 長い | 共通鍵なので今のまま |\n",
     {"守る年数"}, set()),
    ("共通鍵だけの行は今のままで通る", PQ_HEADER + "| 住所の列 | AES-256-GCM | KMS | 365 日ごと | 包み直す | 7 年 | 共通鍵なので今のまま |\n",
     set(), set()),
    ("後ろの 2 列が無い古い表は WARN だけ", OLD_HEADER + "| 住所の列 | AES-256-GCM | KMS | 365 日ごと | 包み直す |\n",
     set(), {"暗号の表"}),
]


def table_rules(path: pathlib.Path) -> tuple:
    """(FAIL の決まりの集合, WARN の決まりの集合) を返す。"""
    items = quiet(check_table, path)[0]
    fails = {rule for _, rule, _, warn in items if not warn}
    warns = {rule for _, rule, _, warn in items if warn}
    return fails, warns


def table_edit_ok(work_dir: pathlib.Path) -> bool:
    """完成例の 1 か所を壊すと、その決まりで落ちること。"""
    ok = True
    text = TABLE_EXAMPLE.read_text(encoding="utf-8")
    edits = (("方式", "AES-256-GCM", "AES-256-ECB"),
             ("入れ替え", "KMS の鍵は 365 日ごとに自動で入れ替え、データ鍵は行を書くたびに作る", "決まったら入れ替える"))
    for rule, old, new in edits:
        if old not in text:
            ok = False
            print(f"FAIL selftest 暗号の表の完成例に「{old}」が無い（{rule} の負例が作れない）")
            continue
        f = work_dir / f"bad-{rule}.md"
        f.write_text(text.replace(old, new, 1), encoding="utf-8")
        if rule not in table_rules(f)[0]:
            ok = False
            print(f"FAIL selftest 暗号の表の [{rule}] の負例が通った")
    return ok


def table_cases_ok(work_dir: pathlib.Path) -> bool:
    ok = True
    for i, (name, table, want_fail, want_warn) in enumerate(TABLE_CASES, 1):
        f = work_dir / f"case-{i}.md"
        f.write_text("## 暗号の表\n\n" + table, encoding="utf-8")
        got = table_rules(f)
        if got != (want_fail, want_warn):
            ok = False
            print(f"FAIL selftest 暗号の表の例「{name}」: 期待 FAIL {sorted(want_fail)} WARN {sorted(want_warn)}、"
                  f"実際 FAIL {sorted(got[0])} WARN {sorted(got[1])}")
    return ok


def selftest_table() -> bool:
    ok = True
    if any(quiet(check_table, TABLE_EXAMPLE)[0]):
        ok = False
        print("FAIL selftest 暗号の表の完成例が FAIL か WARN で鳴った")
    if "穴埋め" not in table_rules(TABLE_TEMPLATE)[0]:
        ok = False
        print("FAIL selftest 暗号の表の雛形が [穴埋め] で落ちない")
    with tempfile.TemporaryDirectory() as tmp:
        cases_ok = table_edit_ok(pathlib.Path(tmp)) and table_cases_ok(pathlib.Path(tmp))
    return ok and cases_ok


def selftest() -> bool:
    cases_ok, count, hit = selftest_cases()
    results = [cases_ok, selftest_safe_example(), selftest_diff(), selftest_table()]
    ok = all(results)
    need = NEED_FAIL | NEED_WARN
    print(f"RESULT: {'PASS' if ok else 'FAIL'} crypto-check --selftest ({count} 例、決まり {len(hit & need)}/{len(need)})")
    return ok


def main(argv):
    if argv and argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv and argv[0] == "--selftest":
        return 0 if selftest() else 1
    if argv and argv[0] == "--table":
        if len(argv) < 2:
            print("使い方: crypto-check.sh --table <設計書.md>…")
            return 2
        bad = False
        for p in argv[1:]:
            if not pathlib.Path(p).is_file():
                print(f"FAIL {p}:0 [ファイル] 無い")
                bad = True
                continue
            bad = any(not warn for *_, warn in check_table(p)) or bad
        return 1 if bad else 0
    mode, base, paths = "diff", "main", []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--all":
            mode = "all"
        elif a == "--base":
            if i + 1 >= len(argv):
                print("使い方: --base <ブランチ>")
                return 2
            base = argv[i + 1]
            i += 1
        elif a.startswith("--base="):
            base = a.split("=", 1)[1]
        elif a.startswith("-"):
            print(f"crypto-check: 知らない引数 {a}")
            return 2
        else:
            paths.append(a)
        i += 1
    for p in paths:
        if not pathlib.Path(p).exists():
            print(f"crypto-check: {p} がありません")
            return 2
    try:
        return run_code(mode, base, paths)
    except SystemExit as e:
        print(e)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
