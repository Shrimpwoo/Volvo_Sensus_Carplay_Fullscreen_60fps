#!/bin/bash
set -eu
cd -- "$(dirname -- "$0")"
case "$#:${1:-}" in
  0:|1:--test) ;;
  *) echo '사용법: bash CarPlayDrag.command [--test]' >&2; exit 2 ;;
esac

work="$(mktemp -d "${TMPDIR:-/tmp}/carplay-drag.XXXXXXXX")"
cleanup() {
  rm -f -- "$work/CarPlayDrag" "$work/test_drag"
  rmdir -- "$work"
}
trap cleanup EXIT

if [[ "${1:-}" == --test ]]; then
  cc -std=c11 -O2 -Wall -Wextra -Werror test_drag.c -o "$work/test_drag"
  "$work/test_drag"
  if [[ "$(uname -s)" != Darwin ]]; then exit 0; fi
elif [[ "$(uname -s)" != Darwin ]]; then
  echo '실행에는 Mac이 필요합니다. 오프라인 검사는 --test로 실행하세요.' >&2
  exit 1
fi

if ! /usr/bin/xcrun --find clang >/dev/null; then
  echo 'Xcode 또는 Command Line Tools가 필요합니다. 터미널에서 xcode-select --install을 실행하세요.' >&2
  exit 1
fi
/usr/bin/xcrun --sdk macosx clang -std=gnu11 -O2 -Wall -Wextra -fobjc-arc \
  -framework AppKit -framework Foundation -framework CoreFoundation \
  -framework ApplicationServices -framework CoreGraphics -framework Security \
  CarPlayDrag.m -o "$work/CarPlayDrag"
if [[ "${1:-}" == --test ]]; then
  echo 'OK · macOS 도구 빌드 완료. 앱을 열거나 입력을 보내지 않았습니다.'
  exit 0
fi
status=0
"$work/CarPlayDrag" || status=$?
if [[ -t 0 ]]; then
  read -r -p '터미널로 돌아와 Return을 누르면 끝납니다. ' || true
fi
exit "$status"
