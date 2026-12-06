#!/usr/bin/env bash
# 誤って落ちない例: rm -rf $dir と sed -i とdate -d、[ -f x ]、/tmp/app.log は、コメントの中なので見ない。
set -euo pipefail

readonly NOTE="rm -rf \$dir と sed -i は文字列の中"
echo "date -d と grep -P と /tmp/app.log も文字列の中。test -f x も同じ"
printf '%s\n' "stat -c %s と awk '\$1 == \"x\"' も文字列の中"
cat <<'EOF'
rm -rf $dir
sed -i 's/a/b/' x
[ -f x ] && date -d yesterday
EOF
cat <<-EOF
	rm -rf ${NOTE}
	readlink -f x
	EOF

work_dir="$(mktemp -d)"
trap 'rm -rf -- "${work_dir:?}"' EXIT
count=0

add_one() {
  local step="$1"
  count=$((count + step))
  LAST_STEP="$step"
  for _ in 1 2; do :; done
}

show_command() {
  local line="$1"
  echo "$line" "${LAST_STEP:-}" "${work_dir:?}/tmp/x"
}

show_command 'rm -rf /tmp/x と書いた文字列'

pick() {
  case "$1" in
    test|rm) echo "型の中の語" ;;
    /tmp/*) echo "型の中の /tmp" ;;
    *) echo "ほか" ;;
  esac
}

add_one 1
pick rm
for name in a b; do echo "$name"; done
rm -rf -- "${work_dir:?}/cache"
cp -- "$0" "${work_dir:?}/"
find "${work_dir:?}" -name '*.log' -delete
echo ok > "${work_dir:?}/out.txt"
echo ok >> "$work_dir/append.txt"
echo ok 2>&1 >&2
if [[ -f "${work_dir}/out.txt" && "$count" == 1 ]]; then echo "数えた: ${count}"; fi
LC_ALL=C awk -F '\t' '$2 == "完了"' "${work_dir:?}/out.txt"
sed -e 's/-i/x/' "${work_dir:?}/out.txt"
files=(rm sed)
echo "${files[@]}" "${#files[@]}" "$#" "$?"
