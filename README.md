# Volvo Sensus CarPlay Full · 0.1.10

IHU 3.2에서 지도와 음악 목록을 움직일 때의 영상 복사와 업로드 지연을 줄이기 위한 시험판입니다. 0.1.9의 **748 × 856 전체화면, 60fps 요청, NV12 형식, 색상 변환, 선형 필터**를 유지합니다. 이 차량에서의 처리 속도와 직접 업로드 지원 여부는 실차 확인이 필요합니다.

> [!CAUTION]
> 순정 CarPlay가 활성화된 IHU 3.2 전용 비공식 앱입니다. 헤드유닛이 손상될 수 있습니다. Lysview나 다른 CarPlay Core 앱과 함께 사용하지 마세요. 설치와 테스트는 주차한 상태에서 진행하세요. Volvo 및 Apple과 무관한 프로젝트입니다.

## Homebrew 1.2.0으로 업데이트 또는 복원

- **Repositories → Refresh → Apps → CarPlay Full → Update** 순서로 0.1.10을 설치합니다. 앱을 미리 삭제하거나 설치용 USB를 준비할 필요가 없습니다.
- **Installed → CarPlay Full → Versions → 0.1.9**에서 복원합니다. 이후 0.1.10이 다시 업데이트로 표시됩니다. 0.1.8, 0.1.7, 0.1.6도 유지합니다.

## 차량에서 비교하기

주차 상태에서 같은 지도를 같은 방향으로 여러 번 드래그하세요. 첫 동작 직후에는 전송 방식을 비교하므로 연속 동작 중간의 초록색 FPS와 손가락을 따라오는 정도를 비교하는 편이 좋습니다. 정지 화면에서는 새 영상이 드물어 FPS가 0까지 내려갈 수 있습니다.

아이폰을 분리하고 CarPlay Full의 `Connect the iPhone.` 화면에서 원하는 모드를 고른 뒤 연결합니다. **버튼 위에 현재 모드가 표시되고 버튼에는 누르면 전환될 모드가 표시됩니다.** 앱 프로세스를 새로 시작하면 Frame rates로 돌아갑니다.

| 현재 모드 | 기본 화면에서 누를 버튼 | 표시 |
|---|---|---|
| Frame rates | 기본값 | IN · DEC · BUF · UI · GL · FPS |
| Timings (ms) | Show timings (ms) | Q · WAIT · UP · DRAW · SWP · FPS |
| Copy & upload | Show timings (ms) → Show copy & upload | AGE · CP · Y · UV · PAIR 또는 DIR · FPS |

### 새로 추가된 Copy & upload

| 표시 | 의미 |
|---|---|
| AGE | 디코더가 영상을 반환한 뒤 CPU 복사를 시작하기까지 걸린 평균 시간(ms). 직접 업로드한 경우 그리기 스레드가 영상을 가져갈 때까지의 시간입니다. 의도적으로 기다리는 시간도 포함됩니다. |
| CP | 실제 표시된 영상 중 앱 메모리에 복사한 프레임의 평균 복사 시간(ms). 전부 직접 업로드한 구간에서는 `--`가 표시될 수 있습니다. |
| Y · UV | 각각 밝기와 색상 텍스처를 전송하는 GL 호출에 걸린 평균 시간(ms) |
| PAIR · DIR | 숫자는 마지막 새 영상과 같은 크기로 준비된 텍스처 쌍의 수입니다. 해당 측정 구간에 직접 업로드된 영상이 한 장이라도 있으면 DIR로 바뀝니다. DIR과 CP 숫자가 같이 보이면 두 경로가 섞인 구간입니다. |
| FPS | 새 영상이 포함된 초당 Qt 버퍼 교환 횟수 |

**Show frame rates**를 누르면 기본 화면으로 돌아갑니다. `PAIR 2`로 유지돼도 정상일 수 있습니다. 직접 업로드나 세 번째 텍스처 쌍의 사용 여부만으로 성능을 판단할 수 없습니다.

### Frame rates

| 지표 | 같은 시간 구간에서 초당 측정하는 값 |
|---|---|
| IN | 앱이 차량 영상 버퍼에서 읽은 H.264 영상 레코드 수. 설정만 포함한 레코드는 제외합니다. |
| DEC | 디코더가 반환한 비어 있지 않은 영상 버퍼 수 |
| BUF | 그리기 스레드에 제공한 프레임 수. CPU 복사본과 직접 업로드 후보를 포함합니다. |
| UI | 새 영상이 들어와 앱이 Qt에 요청한 화면 갱신 횟수 |
| GL | 새 영상을 OpenGL ES에 그리도록 제출한 횟수 |
| FPS | 새 영상이 포함된 Qt 버퍼 교환 신호 횟수. 0.1.9와 같은 기준입니다. |

주황색 `IN!`은 읽을 영상이 남아 있는 동안 디코더 입력 대기열에 여유가 부족해 읽기를 멈춘 적이 있다는 뜻입니다. 이때는 IN까지 낮아질 수 있습니다. IN으로 아이폰의 송신 속도를 직접 측정할 수 없고, FPS로 패널의 물리적 주사율을 측정할 수 없습니다.

| 반복되는 예시 | 먼저 확인할 부분 |
|---|---|
| 28 / 28 / 28 / 28 / 28 / 28 | IN부터 낮습니다. 대기열 경고와 입력 경로를 확인합니다. |
| 60 / 60 / 28 / 28 / 28 / 28 | 최신 영상 위주로 복사했을 수 있습니다. 화면 갱신 간격과 복사 시간을 함께 확인합니다. |
| 60 / 60 / 60 / 28 / 28 / 28 | Qt가 요청을 처리하기 전에 여러 프레임이 합쳐지는지 확인합니다. |
| 60 / 60 / 60 / 60 / 28 / 28 | 화면 갱신 요청은 충분합니다. 그리기 대기, 텍스처 업로드, 화면 교환 지연을 확인합니다. |
| 60 / 60 / 60 / 60 / 60 / 28 | Qt 교환 신호가 빠지거나 집계가 어긋나는지 확인합니다. |

영상 처리 단계가 동시에 진행되므로 한 구간의 작은 차이만으로 원인을 확정할 수 없습니다. 우측 상단의 288 × 48픽셀은 계측 화면이 가리며 터치는 CarPlay에 전달됩니다. 타일, 748 × 480 화면, 교환 신호를 연결하지 못한 경우에는 계측 화면을 숨깁니다.

### Timings (ms)

| 표시 | 측정 구간 |
|---|---|
| Q | 앱이 Qt 알림을 보낸 시점부터 GUI 스레드가 받은 시점까지. 타이머가 먼저 갱신한 경우에도 알림 자체의 지연을 표시합니다. |
| WAIT | 처리 전인 첫 영상 갱신 요청부터 그리기 시작까지 |
| UP | Y·UV 텍스처 준비와 업로드 호출에 걸린 시간 |
| DRAW | 업로드를 제외한 GL 상태 설정, 그리기 제출 및 복원 시간 |
| SWP | 그리기 종료부터 Qt 버퍼 교환 신호까지 |
| FPS | 새 영상이 포함된 초당 버퍼 교환 횟수 |

`--`는 유효한 표본이 없는 경우입니다. 0은 측정값을 밀리초로 반올림한 결과일 수 있습니다. 각 구간은 동시에 진행되거나 서로 다른 프레임에서 측정될 수 있어 단순 합산할 수 없습니다. UP과 DRAW는 앱에서 본 호출 시간이며 GPU 내부 실행 시간을 직접 측정하지 않습니다.

## Homebrew 1.2.0에서 설치

차량에 [Homebrew 1.2.0](https://github.com/aaayd/SPAppstore/releases/tag/1.2.0)이 설치되어 있고 인터넷이 연결돼 있어야 합니다. USB가 필요하지 않습니다.

1. **Repositories → Add repository**에서 아래 주소를 입력하고 **Add**를 누릅니다.

   ```text
   Shrimpwoo/Volvo_Sensus_Carplay_Fullscreen_60fps
   ```

2. **Apps → CarPlay Full**에서 `Sensus CarPlay - S90 trial`과 `0.1.10`을 확인합니다. 새로 설치하는 경우 **Install**을 선택합니다.
3. 이미 다른 저장소의 CarPlay Full을 사용 중이라면 앱 아래 **From …** 또는 저장소 수가 표시된 버튼을 누릅니다. **Which repository?**에서 위 주소의 0.1.10을 선택합니다. **Get CarPlay Full from another repository?**에서 출처와 버전을 확인한 뒤 **Yes**를 선택합니다. 새 저장소만 해당 앱을 제공하면 **Update**가 표시될 수도 있습니다.
4. 출처를 전환하면 이후 업데이트도 그 저장소를 따릅니다. **Replace**나 데이터 삭제 경고가 뜨면 취소하고 이름과 ID를 확인하세요. 기존 앱을 미리 삭제할 필요가 없습니다.
5. 첫 연결 시 iPhone을 분리한 상태로 헤드유닛을 재시작하고 CarPlay Full을 먼저 연 뒤 USB 케이블로 iPhone을 연결합니다. 설치에 필요한 것은 인터넷이며, 이 케이블은 평소 CarPlay 연결용입니다.

[출처 변경 규칙](https://github.com/aaayd/SPAppstore/blob/1.2.0/docs/repositories.md#the-same-app-in-several-repositories)에 따라 **Update all**만으로 다른 저장소로 전환되지 않습니다. 기존 출처와 버전을 기록해 두세요. 이전 버전으로 자동 복구되지는 않습니다. 공개 저장소이지만 [Homebrew 검색 목록](https://github.com/aaayd/SPAppstore/blob/1.2.0/docs/repositories.md#being-found-or-not)에는 표시하지 않습니다.

## 패키지

| 항목 | 값 |
|---|---|
| 앱 | CarPlay Full 0.1.10 |
| PackageID | `0x000000DB` |
| ApplicationVersion | `11` |
| IHU | 3.2 |
| 인덱스 | [spappstore.json](spappstore.json) |
| 앱 파일 | [0x000000DB-0.1.10.zip](packages/0x000000DB-0.1.10.zip) |
| 이전 버전 | [0x000000DB-0.1.9.zip](packages/0x000000DB-0.1.9.zip) · [0x000000DB-0.1.8.zip](packages/0x000000DB-0.1.8.zip) · [0x000000DB-0.1.7.zip](packages/0x000000DB-0.1.7.zip) · [0x000000DB-0.1.6.zip](packages/0x000000DB-0.1.6.zip) |

## 0.1.10의 영상 전송 방식

- 디코더 우선순위는 246으로 유지했습니다. 영상 복사 작업의 우선순위는 운영체제 기본값에서 250으로 조정하도록 요청합니다. 카메라와 통화 우선 처리, 호환성 검사 및 터치 전달은 유지했습니다.
- 실제 출력 형식, 메모리 범위, 행 간격, 여유 버퍼를 확인하고 디코더 출력 버퍼를 한 번에 하나만 빌립니다. 패딩이 있는 경우 [GL_EXT_unpack_subimage](https://registry.khronos.org/OpenGL/extensions/EXT/EXT_unpack_subimage.txt)가 지원될 때만 보이는 영역을 직접 업로드합니다. 사용 후 Qt의 메모리 읽기 설정을 복원합니다. 두 평면의 전송 호출이 끝나야 버퍼를 반환합니다.
- 초기 16개의 일반 복사 표본을 모은 뒤 조건이 맞으면 직접 업로드 표본 16개와 비교합니다. 그리기 스레드 지연과 총 전송 비용이 기준을 초과하거나 GL 오류가 나면 직접 업로드를 중단합니다. 오류가 나면 같은 프레임의 두 평면을 복사해 재시도합니다.
- 두 쌍의 텍스처로 24개 표본의 업로드 평균이 8ms 이상이고 선택적 텍스처 해제가 가능할 때 세 번째 쌍을 시험합니다. 다음 24개 표본의 평균이 최소 1ms 개선돼야 세 쌍을 유지합니다. 할당에 쓴 프레임은 비교에서 제외합니다. 메모리가 부족하면 두 쌍 또는 한 쌍으로 돌아갑니다.
- `[transfer]` 로그에 전송 시간과 사용 가능한 GL·EGL 확장을 기록합니다. [GL_OES_EGL_image](https://registry.khronos.org/OpenGL/extensions/OES/OES_EGL_image.txt) 지원만으로는 이 디코더의 출력을 공유할 수 있는지 확인할 수 없습니다. EGLImage를 이용한 완전한 메모리 공유는 활성화하지 않았습니다. 직접 업로드도 GL 드라이버 내부에서 복사가 발생할 수 있습니다.
- 0.1.9의 최신 영상 선택, 지연된 Qt 알림을 보완하는 타이머, 전체화면용 계측 영역을 유지합니다. [이전 버전의 측정 기록](https://github.com/Shrimpwoo/Volvo_Sensus_Carplay_Fullscreen_60fps/blob/9ccaf79ad01bd5b623ad04ea0c67f214fba4941f/README.md)에서 0.1.8과 0.1.9 비교를 확인할 수 있습니다.

## 검증 범위

PC에서 ARM 실행 파일에 모의 NV12 영상을 공급해 화면에 해당하는 Y와 UV 바이트를 검사했습니다. 패딩이 섞이지 않는지, 직접 업로드가 느리거나 실패했을 때 복사 방식으로 복구하는지, 연결 해제 때 버퍼가 반환되는지, 세 번째 텍스처 쌍의 효과에 따라 선택이 달라지는지 시험했습니다. PC의 가상 시간으로는 차량 CPU·GPU 속도와 실제 드라이버 동작을 검증할 수 없습니다.

[Homebrew 1.2.0 도구](https://github.com/aaayd/SPAppstore/tree/1.2.0/tools)로 인덱스와 ZIP을 검사했습니다. PC용 서비스에서 0.1.9 → 0.1.10 → 0.1.9 → 0.1.10 순서로 설치하고 각 단계의 앱 파일 14개와 시험 데이터 보존을 확인했습니다.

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
