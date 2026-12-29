# Drag Test 0.1.30 · 주차 중 지도 드래그 시험

Volvo Sensus IHU 3.2의 **별도 앱**입니다. 0.1.29 B에서 확인한 누름 1회, 이동 20회, 해제 1회를 [SensusCarPlay](https://github.com/klusekP/SensusCarPlay)의 입력 경로로 보냅니다. 기준 화면은 748 × 856이며 가운데에서 오른쪽으로 240px 이동합니다. 이 거리는 손가락 좌표의 차이입니다. 실제 지도 이동량은 지도 앱에 따라 다릅니다.

> [!IMPORTANT]
> **별도 수신기 SensusCarPlay 1.0.11-beta가 필요합니다.** 순정 CarPlay나 CarPlay Full에 연결된 iPhone만으로는 실행할 수 없습니다. 이 ZIP에는 시험 화면만 포함됩니다. 수신기를 설치하거나 시작하거나 설정을 바꾸지 않습니다. 두 프로젝트 모두 비공식입니다. 실차 검증은 아직 하지 않았습니다.

## 차량에서 한 번 실행하기

1. 안전한 곳에 주차하고 차량을 정지 상태로 유지하세요. 앱은 기어, 속도, 지도 내용, 팝업을 판별하지 못합니다. CarPlay Full과 Lysview를 종료합니다.
2. 기존 **Homebrew → Repositories → Refresh → Apps → Drag Test → Install**을 선택합니다. 저장소가 없다면 `Shrimpwoo/Volvo_Sensus_Carplay_Fullscreen_60fps`를 추가하세요. 시험 앱은 `0x000000F4`이며 CarPlay Full `0x000000DB`는 0.1.29로 유지됩니다.
3. 별도로 설치한 [SensusCarPlay 1.0.11-beta](https://github.com/klusekP/SensusCarPlay) `0x000000E9`를 엽니다. 이 수신기는 아이폰 연결, 오디오와 통화, 계기판 지도 및 순정 CarPlay 동작에 영향을 줄 수 있습니다. [수신기 설명과 변경 내역](https://github.com/klusekP/SensusCarPlay#readme)을 먼저 확인하세요. 이번 시험에 차량 시작 시 자동 실행은 필요 없습니다. 수신기를 사용하지 않는다면 아래 Mac 시험을 선택할 수 있습니다.
4. USB 연결은 수신기의 안내에 따릅니다. iPhone을 분리한 상태에서 **Connect**를 누르고 연결 안내가 나타나면 케이블을 연결합니다. 아이폰에서 연결을 승인하고 지도 앱을 엽니다. 지도 중앙에 버튼, 핀, 알림, 경로 안내가 없는 곳을 선택하세요.
5. 연결을 유지한 채 **Home**에서 **Drag Test**로 전환하고 타일을 눌러 전체 화면을 엽니다. 수신기의 기존 화면은 뒤로 가야 합니다. **시험 화면에 실시간 지도가 보이고 양옆 청록색 표시 사이가 비어 있을 때만** 다음 단계로 넘어가세요. 검은 화면, 화면 깨짐, 디코더 오류 또는 정지 영상이면 실행하지 마세요.
6. **I’m parked** 확인란을 탭하고 **Hold for 1.2 s**를 길게 누릅니다. **Release to start**가 뜨면 손을 떼세요. 2초 후 드래그를 한 번 시도합니다. 대기 중이나 드래그 중 앱 화면 어디든 누르면 중지합니다. 지도에 직접 한 터치는 아이폰으로 전달하지 않습니다.
7. 지도상의 도로나 지명이 움직였는지 확인하세요. **Reset**은 시험 상태만 초기화합니다. 반복 실행하려면 다시 확인하고 길게 눌러야 합니다. 결과를 남기려면 상태 문구와 지도 이동 여부를 기록하세요. QR은 필요 없습니다. 위치 정보가 보이는 사진을 공유할 때는 가려 주세요.

## 결과 읽기

| 표시 | 확인할 내용 |
|---|---|
| No receiver session | 수신기 측 영상·입력 세션이 준비되지 않았거나 연결 상태 갱신이 멈췄습니다. SensusCarPlay 버전과 아이폰 연결을 확인합니다. |
| Full view required / Receiver already on screen | Drag Test가 전면 전체 화면이어야 하며 다른 수신기 화면이 열려 있으면 안 됩니다. |
| Waiting for video / Video decoder error / Unsupported image size | 새 프레임이 그려지고 748 × 856 영상이 확인될 때까지 입력을 보내지 않습니다. 앱 전환 시 수신기가 종료되거나 디코더를 사용할 수 없으면 여기서 멈춥니다. |
| Submitted to receiver | 22건을 수신기 입력 큐에 기록했습니다. 아이폰이 받았는지와 지도가 움직였는지는 별도로 확인해야 합니다. |
| Test stopped / Receiver error | 취소, 전면 화면 이탈, 영상 정지, 긴 지연, 연결 또는 입력 주체 변경으로 중단했습니다. 같은 세션과 입력 순서가 유효할 때만 마지막 위치에서 해제를 한 번 시도합니다. 연결이 끊겼을 때 해제는 보장되지 않습니다. |

시험을 마치면 Drag Test에서 나옵니다. 수신기까지 종료하려면 iPhone을 분리하고 SensusCarPlay에서 **Stop**을 확인하세요. Drag Test의 **STOP**은 이번 제스처만 중지합니다. **Homebrew → Apps → Drag Test → Uninstall**로 시험 앱만 제거할 수 있습니다. 외부 수신기의 설정과 순정 CarPlay 복귀는 해당 수신기 안내를 따르세요.

## 구현과 제한

기존 [CarPlay Core의 carplay_press](../carplay-core/core/carplay.c#L1035)는 이미 감지된 터치를 선택하고 새 좌표 인자를 받지 않습니다. 이 실행 파일에는 기존 Qt 마우스 생성자 탐색, CE SendInput, DiPO 변경, 로컬 슬라이더가 없습니다.

수신기의 [기본 화면](https://github.com/klusekP/SensusCarPlay-Source/blob/e9e8c5f6351948a73a8d050e7a2f2966ccda2b5b/qml/main.qml#L381)이 사용하는 [shared::touch](vendor/src/shared.h#L75)에 같은 형식의 좌표를 전달합니다. [수신기](https://github.com/klusekP/SensusCarPlay-Source/blob/e9e8c5f6351948a73a8d050e7a2f2966ccda2b5b/src/session.h#L420)는 비동기로 읽으며 연속 이동 여러 건을 합칠 수 있습니다. 큐에는 아이폰 수신 확인이 없습니다. 공유 형식은 버전에 따라 달라질 수 있습니다. 앱은 공유 영역 형식과 상태를 검사하며 수신기 빌드 번호를 직접 판별할 수 없습니다.

- (254, 428)에서 누름, 12px씩 오른쪽으로 20회 이동, (494, 428)에서 해제합니다. 간격은 최소 50ms이며 20ms 주기로 정확히 실행되는 모의 환경에서는 60ms입니다. 150ms 초과 지연은 중단합니다.
- 수신기 실행 및 연결 번호, 입력 순서, 전면 창, 새 영상과 그리기를 확인합니다. 다른 화면과 동시 입력을 허용하지 않습니다. 상태 확인과 실제 기록 사이의 경합, 비정상 종료나 외부 화면 변경까지 차단할 수는 없습니다.
- 지도 영상과 터치 화면을 저장하지 않습니다. 앱의 로컬 `data/view.log`에 상태, 이동 횟수와 디코더 진단이 남습니다.

## 개발자 검증

저장소 루트에서 Python 3.12, ziglang 0.17.1, PySide6 6.7.3, Unicorn 2.1.4를 사용했습니다. Windows에서 다음 명령을 실행합니다.

```powershell
python receiver-test/build.py --package
python receiver-test/tests/panel.py
python receiver-test/tests/arm.py
```

`--package`를 생략하면 ARM 실행 파일만 만듭니다. 이 옵션을 사용하면 로컬 ZIP과 Homebrew 인덱스를 갱신합니다. UI 검사는 Qt 6 오프스크린에서 실행하며 차량의 Qt 5.1 동작은 실차에서 확인해야 합니다. ARM 검사는 제스처 코드와 실제 수신기 헤더를 격리된 모의 영역에서 실행합니다. 차량의 디코더, iPhone, 수신기 프로세스를 실행하지 않습니다.

소스 출처와 라이선스는 [NOTICE](NOTICE.txt) 및 [GPL v3](vendor/LICENSE)에 있습니다. 별도 실행 파일에는 이 디렉터리의 코드와 OpenIHU 런타임을 사용합니다.

## Mac에서 별도로 시험하기

[Mac 도구 다운로드](../packages/CarPlayDrag-Mac-0.1.30.zip) · [한국어 실행 안내](../tools/carplay-simulator/README.ko.md)

실제 iPhone과 Apple CarPlay Simulator가 필요합니다. Mac에서 진행한 결과는 차량 수신기 시험과 별개입니다.
