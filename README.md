# Volvo Sensus CarPlay Full · 0.1.8 진단판

Volvo Sensus IHU 3.2의 748 × 856 전체화면에서 어느 단계부터 프레임이 줄어드는지 비교하는 빌드입니다. 0.1.7의 영상 처리 방식을 유지하고 표시 항목을 늘렸습니다. **이 버전의 목적은 원인 구분이며 실차 성능 향상은 확인되지 않았습니다.**

> [!CAUTION]
> 순정 CarPlay가 활성화된 IHU 3.2 전용 비공식 앱입니다. 헤드유닛이 손상될 수 있습니다. Lysview나 다른 CarPlay Core 앱과 함께 사용하지 마세요. 설치와 테스트는 주차한 상태에서 진행하세요. Volvo 및 Apple과 무관한 프로젝트입니다.

## 주차 중 확인 방법

전체화면에 들어가면 우측 상단에 아래 지표가 순서대로 나타납니다. 처음에는 `--`가 보이고 약 1초 분량을 모으면 수치가 표시됩니다. 음악 목록과 지도를 각각 10초 이상 연속으로 스크롤하세요. 가운데 구간에서 반복되는 여섯 숫자와 `IN!` 표시 유무를 기록하세요. 정지 화면은 새 영상이 드물어 0까지 내려갈 수 있습니다.

| 지표 | 같은 시간 구간에서 초당 측정하는 값 |
|---|---|
| IN | 앱이 차량 영상 버퍼에서 읽은 H.264 영상 레코드 수. 설정만 포함한 레코드는 제외합니다. |
| DEC | 디코더가 반환한 비어 있지 않은 영상 버퍼 수 |
| BUF | 앱의 표시용 메모리로 복사가 끝난 프레임 수 |
| UI | 새 영상이 들어와 앱이 Qt에 요청한 화면 갱신 횟수 |
| GL | 새 영상을 OpenGL ES에 그리도록 제출한 횟수 |
| FPS | 새 영상이 포함된 Qt 버퍼 교환 신호 횟수. 0.1.7의 초록색 값과 같은 기준입니다. |

주황색 `IN!`은 읽을 영상이 남아 있는 동안 디코더 입력 대기열에 여유가 부족해 읽기를 멈춘 적이 있다는 뜻입니다. 이때는 IN까지 낮아질 수 있습니다. IN으로 아이폰의 송신 속도를 직접 측정할 수 없고, FPS로 패널의 물리적 주사율을 측정할 수 없습니다.

| 반복되는 예시 | 먼저 확인할 부분 |
|---|---|
| 28 / 28 / 28 / 28 / 28 / 28 | IN부터 낮습니다. 대기열 경고와 입력 경로를 확인합니다. |
| 60 / 60 / 28 / 28 / 28 / 28 | 복사 전에 건너뛴 화면과 메모리 복사 시간을 확인합니다. |
| 60 / 60 / 60 / 28 / 28 / 28 | Qt가 요청을 처리하기 전에 여러 프레임이 합쳐지는지 확인합니다. |
| 60 / 60 / 60 / 60 / 28 / 28 | 화면 갱신 요청은 충분합니다. 그리기 대기, 텍스처 업로드, 화면 교환 지연을 확인합니다. |
| 60 / 60 / 60 / 60 / 60 / 28 | Qt 교환 신호가 빠지거나 집계가 어긋나는지 확인합니다. |

영상 처리 단계가 동시에 진행되므로 한 구간의 작은 차이만으로 원인을 확정할 수 없습니다. 우측 상단의 288 × 48픽셀은 계측 화면이 가리며 터치는 CarPlay에 전달됩니다. 타일, 748 × 480 화면, 교환 신호를 연결하지 못한 경우에는 계측 화면을 숨깁니다.

## Homebrew 1.2.0으로 업데이트 또는 복원

이 저장소에 0.1.8이 게시된 뒤에는 **Repositories → Refresh → Apps → CarPlay Full → Update** 순서로 업데이트합니다. 기존 앱을 삭제하거나 설치용 USB를 사용할 필요가 없습니다. **Installed → CarPlay Full → Versions**에서 초록색 숫자만 있는 0.1.7이나 계측 화면이 없는 0.1.6으로 돌아갈 수 있습니다. 이전 버전을 설치하면 새 버전이 다시 업데이트로 표시됩니다.

## Homebrew 1.2.0에서 설치

차량에 [Homebrew 1.2.0](https://github.com/aaayd/SPAppstore/releases/tag/1.2.0)이 설치되어 있고 인터넷이 연결돼 있어야 합니다. USB가 필요하지 않습니다.

1. **Repositories → Add repository**에서 아래 주소를 입력하고 **Add**를 누릅니다.

   ```text
   Shrimpwoo/Volvo_Sensus_Carplay_Fullscreen_60fps
   ```

2. **Apps → CarPlay Full**에서 `Sensus CarPlay - S90 trial`과 `0.1.8`을 확인합니다. 새로 설치하는 경우 **Install**을 선택합니다.
3. 이미 다른 저장소의 CarPlay Full을 사용 중이라면 앱 아래 **From …** 또는 저장소 수가 표시된 버튼을 누릅니다. **Which repository?**에서 위 주소의 0.1.8을 선택합니다. **Get CarPlay Full from another repository?**에서 출처와 버전을 확인한 뒤 **Yes**를 선택합니다. 새 저장소만 해당 앱을 제공하면 **Update**가 표시될 수도 있습니다.
4. 출처를 전환하면 이후 업데이트도 그 저장소를 따릅니다. **Replace**나 데이터 삭제 경고가 뜨면 취소하고 이름과 ID를 확인하세요. 기존 앱을 미리 삭제할 필요가 없습니다.
5. 첫 연결 시 iPhone을 분리한 상태로 헤드유닛을 재시작하고 CarPlay Full을 먼저 연 뒤 USB 케이블로 iPhone을 연결합니다. 설치에 필요한 것은 인터넷이며, 이 케이블은 평소 CarPlay 연결용입니다.

[출처 변경 규칙](https://github.com/aaayd/SPAppstore/blob/1.2.0/docs/repositories.md#the-same-app-in-several-repositories)에 따라 **Update all**만으로 다른 저장소로 전환되지 않습니다. 기존 출처와 버전을 기록해 두세요. 이전 버전으로 자동 복구되지는 않습니다. 공개 저장소이지만 [Homebrew 검색 목록](https://github.com/aaayd/SPAppstore/blob/1.2.0/docs/repositories.md#being-found-or-not)에는 표시하지 않습니다.

## 패키지

| 항목 | 값 |
|---|---|
| 앱 | CarPlay Full 0.1.8 |
| PackageID | `0x000000DB` |
| ApplicationVersion | `9` |
| IHU | 3.2 |
| 인덱스 | [spappstore.json](spappstore.json) |
| 앱 파일 | [0x000000DB-0.1.8.zip](packages/0x000000DB-0.1.8.zip) |
| 이전 버전 | [0x000000DB-0.1.7.zip](packages/0x000000DB-0.1.7.zip) · [0x000000DB-0.1.6.zip](packages/0x000000DB-0.1.6.zip) |

## 변경 내용과 검증

- NV12의 748바이트 행에서 마지막 44바이트를 VFP 명령으로 복사합니다. 시작 시 두 복사 방식을 비교하고, 정렬 조건이 맞지 않으면 기본 복사 방식을 사용합니다.
- 새 프레임마다 Y·UV 텍스처 두 쌍을 교대로 사용합니다. 두 번째 쌍을 할당하지 못하면 한 쌍으로 복구합니다. 동일 화면을 다시 그릴 때는 이미 올린 텍스처를 사용합니다.
- 전체 영상이 앱 영역을 덮을 때 QML 배경 채우기를 생략합니다. 불필요한 셰이더 분기와 중복 상태 갱신을 줄였습니다.
- 기존의 디코더, Qt 렌더 루프, 화면 우선순위, 호환성 검사와 터치 처리를 유지했습니다. 차량 드라이버의 외부 버퍼 공유 지원이 확인되지 않아 Zero-Copy는 사용하지 않습니다.
- `[speed]`는 입력·디코딩·그리기 횟수, `[copy]`는 복사와 생략, `[pace]`는 새 영상에 대한 Qt 버퍼 교환 간격을 기록합니다. [0.1.6 로그 분석기](docs/s90-fps.html)는 0.1.8에서도 사용할 수 있습니다. 화면에 FPS를 표시하는 데 로그 파일은 필요하지 않습니다.

화면이 안정되면 음악 목록과 지도를 각각 20초간 연속으로 스크롤해 비교하세요. 별도의 카메라로 240fps 촬영 시 연속 동작에서 약 4장마다 바뀌면 60fps, 약 8장마다 바뀌면 30fps에 해당합니다. 정지 화면과 전환 구간은 제외하세요. 버퍼 교환 횟수와 실제 패널 표시 횟수는 다를 수 있습니다.

PC에서는 모의 28fps와 60fps 입력, 28fps로 제한한 렌더링, 교환 신호 누락, 디코더 입력 대기열 포화, 영상 정지 중 QML 다시 그리기, GPU 할당 실패, 전체화면과 타일 전환, 후방 카메라 및 통화 우선 처리 등을 시험했습니다. [Homebrew 1.2.0 도구](https://github.com/aaayd/SPAppstore/tree/1.2.0/tools)로 인덱스와 ZIP을 확인했습니다. PC용 서비스에서 0.1.7 → 0.1.8 → 0.1.7 순서로 설치해 두 차례 모두 앱 파일 14개의 내용과 시험 데이터 보존을 확인했습니다.

## 빌드와 테스트

이 저장소는 수정한 Core 소스를 포함합니다. 추가 서브모듈이 필요하지 않습니다. Python 3.12와 Zig 0.17.1을 사용했습니다.

```powershell
python -m pip install ziglang==0.17.1 pillow PySide6 unicorn==2.1.4
python carplay-core/build.py --app .
$env:APP_PKG = (Resolve-Path .\build\pkg).Path
python carplay-core/tests/test_unit.py
python tests/test_page.py
```

Homebrew 1.2.0 소스의 `tools/repo-tool.py`로 배포본을 확인할 수 있습니다.

```powershell
python path/to/SPAppstore/tools/repo-tool.py check Shrimpwoo/Volvo_Sensus_Carplay_Fullscreen_60fps
```

## 출처와 라이선스

- [CarPlay Full](https://github.com/nis057489/Sensus_Fullscreen_Carplay/tree/1867f7eb8d417f6d32d2fe9eec2a555d7a6163d4) 0.1.5와 [CarPlay Core](https://github.com/nis057489/Sensus-CarPlay-Core/tree/72525c9eec625f45003d743a5984780990912854)를 기반으로 수정했습니다. 원작은 [Lysview](https://github.com/Lystic317/lysviewv2.0)입니다.
- 앱과 Core는 [GPL 2.0](LICENSE)을 따릅니다. [앱 저작권 고지](NOTICE.txt)와 [Core 저작권 고지](carplay-core/NOTICE.txt)를 참고하세요.
- `carplay-core/ihu` 빌드 도구는 [PolyForm Noncommercial 1.0.0](carplay-core/ihu/LICENSE.md), [OpenIHU SDK](carplay-core/ihu/openihu/LICENSE)는 MIT 라이선스를 따릅니다. 이 프로젝트는 비상업적 시험용입니다.
- Volvo 펌웨어, 차량 로그, Homebrew 설치 파일은 배포물에 포함되지 않습니다.
