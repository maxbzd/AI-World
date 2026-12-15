#!/usr/bin/env bash
# Linux. Run from a full AI-World clone. The working tree and existing saves are not modified.
set -euo pipefail
umask 077
if [[ $# -gt 1 || ( $# -eq 1 && "$1" != --build-only ) ]]; then
  echo 'Использование: bash play.sh [--build-only]' >&2
  exit 2
fi
for tool in git tar sha256sum cargo python3 mktemp; do
  command -v "$tool" >/dev/null || { echo "Не найдена команда: $tool" >&2; exit 1; }
done
source_rev=baf7050efa3c7a346de0c929912dfc392110dcfe
repo=$(git rev-parse --show-toplevel)
if ! git -C "$repo" cat-file -e "$source_rev^{commit}" 2>/dev/null; then
  echo 'Нужен полный клон AI-World с коммитом baf7050. Архив ZIP и сокращённая история не подходят.' >&2
  exit 1
fi
kit=$(cd -- "$(dirname -- "$0")" && pwd -P)
r2="$kit/../desktop-r2"
r21="$kit/../desktop-r21"
verify() {
  local sum=$1 file=$2
  [[ -f "$file" ]] || { echo "Нет файла: $file" >&2; exit 1; }
  [[ "$(sha256sum < "$file")" == "$sum  -" ]] || { echo "Не совпала SHA-256: $file" >&2; exit 1; }
}
verify b7f20b0c9e01a5d0dff27311d77fdf6a56a29d06aa4126420f9c6541ac6a55d4 "$r2/AIWorld-Desktop-R2.patch"
verify 41b8a47f4101da09a2448f8aa3dbfc7395a4dc0d2c569937256a2ea59d1c8192 "$r2/SHA256SUMS.txt"
verify 760d91048bbd096f53c5a7cc00736cb8c3e0f5502324266c8b97078380b5b480 "$r21/AIWorld-Desktop-R2.1-addon.patch"
verify 4a8445baaac5b4d38fb7fb6a160de2e9533071b4696d87061c2b4d65c4ca9017 "$r21/BEFORE-R2.txt"
verify 41c33878544764c2cfaea58a34159656bdb28d83aebdf3137ee345363227f404 "$kit/BEFORE-R21.txt"
verify 1091f538d4daaa16e4e56049408bd2922f6d7c2a7932d65bb3ead31ac28573ba "$kit/AIWorld-Desktop-R2.2-addon.patch"
verify cf02e9a2b96259537df0b5815049596154de4aba592ac06fdfb2a1298207ee53 "$kit/SHA256SUMS.txt"

run=$(mktemp -d "${HOME:?}/AIWorld-R2.2.XXXXXXXX")
printf 'Новая копия: %s\n' "$run"
mkdir "$run/source" "$run/profile"
git -C "$repo" archive --format=tar "$source_rev" | tar -xf - -C "$run/source"
cd "$run/source"
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE
export GIT_CEILING_DIRECTORIES="$run"
apply_patch() {
  git apply --check --whitespace="$1" "$2"
  git apply --whitespace="$1" "$2"
  sha256sum --check --quiet "$3"
}
apply_patch nowarn "$r2/AIWorld-Desktop-R2.patch" "$r2/SHA256SUMS.txt"
sha256sum --check --quiet "$r21/BEFORE-R2.txt"
apply_patch error-all "$r21/AIWorld-Desktop-R2.1-addon.patch" "$kit/BEFORE-R21.txt"
apply_patch error-all "$kit/AIWorld-Desktop-R2.2-addon.patch" "$kit/SHA256SUMS.txt"
echo 'R2 → R2.1 → R2.2: контрольные суммы совпали.'

cargo build --locked -p aiworld-app --bin AIWorld --target-dir "$run/target"
[[ ! -e "$run/game" && ! -L "$run/game" ]]
python3 scripts/stage_app.py "$run/target/debug/AIWorld" "$run/game"
printf '%s\n' '{"mode":"mock","keys":{},"check_updates":false,"paid_ok":false}' > "$run/profile/settings.json"
cat > "$run/start.sh" <<'START'
#!/usr/bin/env bash
set -eu
here=$(cd -- "$(dirname -- "$0")" && pwd -P)
export AIWORLD_HOME="$here/game"
exec "$here/game/AIWorld" --data "$here/profile" --port 0
START
printf 'Повторный запуск того же профиля: bash %q\n' "$run/start.sh"
if [[ ${1-} != --build-only ]]; then
  exec bash "$run/start.sh"
fi
