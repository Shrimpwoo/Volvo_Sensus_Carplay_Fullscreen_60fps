# Sensus FPS Analyzer · CarPlay Full 0.1.13 및 0.1.12

주차 중 기록한 한 세션의 QR 사진을 읽어 네 진단 화면을 같은 시간축에 표시합니다. 0.1.13 기록에는 영상 입력과 화면 교환 사이의 간격, 버퍼 구성, 복사 방식별 시간도 표시합니다. 사진과 결과는 PC에서만 처리합니다. 인터넷 연결이나 별도 서버가 필요하지 않습니다.

## Windows에서 사용하기

1. 차량에서 아이폰을 분리하고 **CarPlay Full → FPS test → Show QR code**를 엽니다. [측정 방법](../../README.md#한-번의-테스트로-네-화면-기록하기)을 참고하세요.
2. **Page 1 of N**부터 **Next**로 넘기며 페이지별로 한 장씩 일반 사진을 찍습니다. QR 네 모서리와 흰 여백을 모두 담고 반사와 흔들림을 피하세요. 카메라의 링크 열기 기능은 사용하지 않아도 됩니다.
3. 사진을 PC로 옮겨 `SensusFPS.exe`를 실행합니다. **QR 사진 추가**에서 같은 세션 사진을 모두 선택합니다. HEIC, HEIF, JPEG, PNG, WebP, BMP 사진과 CP13 또는 CP12 코드가 담긴 UTF-8 텍스트 파일을 지원합니다. 여러 코드는 줄바꿈이나 공백으로 구분합니다. **Ctrl+V**로 이미지나 코드 문자열을 붙여 넣을 수도 있습니다.
4. 사진은 순서가 바뀌어도 됩니다. 한 사진의 여러 QR을 읽을 수 있으며 같은 페이지는 한 번만 반영됩니다. 빠진 번호가 표시되면 해당 사진만 추가합니다. 같은 번호의 내용이 다르거나 검사값이 맞지 않으면 **초기화** 후 같은 세션의 사진만 다시 선택하세요. 다른 세션을 읽을 때도 **초기화**를 누릅니다. 기존 결과 파일은 유지됩니다.
5. **분석 보고서 만들기**를 누르면 기본 브라우저에 보고서가 열립니다. **폴더 열기**로 출력 파일을 확인합니다. 기본 경로는 실행 파일 옆의 `measurements/CarPlay-XXXXXXXX/`입니다. 쓰기 권한이 없다면 **저장 위치 변경**을 사용하세요.

| 출력 | 용도 |
|---|---|
| `report.html` | 다른 파일 없이 열 수 있는 한국어 보고서. 그래프에서 같은 시점의 수치 확인, 20 FPS 미만과 30 FPS 이상 구간 비교 |
| `samples.csv` | 엑셀 등에서 열 수 있는 UTF-8 표. 각 행에 상대 종료 시각과 구간 길이, 지표, 전송 상태가 기록되고 측정 불가 값은 빈칸으로 표시 |
| `record.json` | 세션 정보와 구간별 원본 수치. 측정 불가 값은 -1로 표시 |

세션 버전은 QR 데이터 형식을 따릅니다. 0.1.13에서 다시 표시한 0.1.12 기록도 CP12로 읽습니다. CP12의 CSV와 JSON에는 기존 필드만 내보냅니다. 새 항목을 0으로 채우지 않습니다.

평균 FPS는 새 영상이 포함된 Qt 버퍼 교환 횟수를 유효 시간으로 나눕니다. 2.5초가 넘는 GUI 측정 공백은 시간 비율과 평균에서 제외합니다. 유효 구간에 새 영상이 없으면 0 FPS로 집계합니다. P95와 P99는 기록 중 새 영상 교환 간격의 95·99백분위 근삿값입니다. 입력이 뜸한 시간도 포함하며 2500ms 초과는 `>2500`으로 표시합니다. 정지 화면에서 새 영상이 드물어질 수 있으므로 연속 스크롤 구간을 따로 보세요. 측정 당시 앱 이름이나 동작은 기록하지 않습니다. [지표 설명](../../README.md#실차에서-비교하기)을 참고하세요.

## 0.1.13에서 추가된 지표

시간 그래프를 누르거나 슬라이더로 구간을 고르면 네 진단 화면 아래에 같은 구간의 세부 정보가 표시됩니다. 최대 간격 그래프에서 입력과 교환이 모두 길어졌는지 먼저 살펴보세요. 두 값은 서로 다른 시점에서 관찰하며 각 간격은 끝나는 구간에 기록됩니다. 같은 구간의 두 최댓값이 같은 영상의 지연을 의미하지는 않습니다.

| CSV 및 JSON 필드 | 의미 |
|---|---|
| `pitch` · `slice_height` | 디코더가 사용하는 행 간격(바이트)과 패딩을 포함한 높이(행) |
| `buffers` · `min_buffers` · `spare` | 출력 버퍼 설정 개수, 최소 필요 개수, 두 값의 차이. 실행 중 비어 있는 버퍼 수는 달라질 수 있습니다. |
| `wide_direct` | 직접 업로드한 장수(`direct`) 중 패딩을 포함한 장수 |
| `bulk` | 복사 후 표시된 장수(`packed`) 중 패딩을 포함해 블록 단위로 복사한 장수 |
| `bulk_ms` · `row_ms` | 화면에 사용된 블록 복사본과 그 외 행별 복사본의 각 평균 복사 시간 CP(ms) |
| `max_in_ms` · `max_swap_ms` | 앱이 읽은 영상 입력 간격과 새 영상 버퍼 교환 간격의 구간별 최댓값(ms) |
| `in_long` · `swap_long` | 각각의 간격이 100ms를 초과한 횟수 |
| `cpu_state` | 업로드 스레드 CPU 시간 계측 상태. 1은 사용 가능, 0은 사용 불가, -1은 확인 불가 |
| `unpack_rows` | GL의 행 간격 지정 확장 지원 여부. 1은 지원, 0은 미지원, -1은 확인 불가 |
| `direct_ms` | 직접 업로드한 영상의 평균 UP(ms). 복사 시간과는 측정하는 단계가 다릅니다. |

세션 요약의 처리 시간은 구간별 평균을 해당 방식의 장수로 가중한 근삿값입니다. 전송 상태는 한 구간에 직접 업로드가 한 장이라도 있으면 `DIR`입니다. 추가된 상태는 `PAD`(9, 패딩을 포함한 블록 복사), `LIMIT`(10, 블록 복사 시험이 느려 행별 복사로 복귀), `BOUND`(11, 패딩 처리에 필요한 버퍼 범위 조건 불충족)입니다.

## 소스에서 실행하기

Windows 실행 파일을 이미 받았다면 아래 단계는 생략합니다. 저장소 최상위 폴더에서 Python 3.12와 Tk를 사용합니다.

```powershell
python -m pip install -r tools/fps/requirements.txt
python tools/fps/analyzer.py
```

사진 경로를 인수로 전달하면 창 없이 복원합니다. `--out`을 생략하면 현재 작업 폴더 아래 `measurements`에 저장합니다.

```powershell
python tools/fps/analyzer.py --out measurements page2.heic page1.jpg
```

[ARM 시뮬레이션](../../README.md#빌드와-테스트)을 실행한 다음 아래 명령으로 생성된 QR과 저장 파일을 대조할 수 있습니다.

```powershell
python tools/fps/test_roundtrip.py -v
```

다른 빌드의 `build/test` 폴더를 대조하려면 환경 변수 `SENSUS_TEST_ROOT`에 해당 경로를 지정합니다. ARM 출력 없이 QR 형식과 오류 처리만 확인하려면 `python tools/fps/test_roundtrip.py Protocol -v`를 실행하세요.

Windows에서 실행 파일을 빌드하려면 새 가상 환경에 위 의존성을 설치한 뒤 다음을 실행합니다.

```powershell
python -m pip install pyinstaller==6.22.3
python -m PyInstaller --onefile --windowed --noupx --workpath build/pyinstaller --distpath build/pc --specpath build/spec --name SensusFPS --collect-all pillow_heif --exclude-module numpy --exclude-module matplotlib --exclude-module scipy tools/fps/analyzer.py
```

## QR 형식

첫 부분은 `CP13:XXXXXXXX:01:02:` 또는 `CP12:XXXXXXXX:01:02:` 형식입니다. 순서대로 형식, 전체 데이터의 CRC32, 페이지 번호, 전체 페이지 수입니다. 뒤에는 370바이트 이하의 데이터를 패딩 없는 Base32로 인코딩합니다. 전체 데이터를 재조립한 뒤 검사값을 확인합니다. 검사값은 코드의 출처를 인증하지 않습니다.

QR 바이너리 헤더는 리틀 엔디언 `<4s4BIhhI`입니다. 각 구간에는 32비트 변경 마스크와 기존 32개 필드 중 바뀐 필드의 차이 값이 들어갑니다. CP13은 그 뒤에 16비트 변경 마스크와 추가된 16개 필드의 차이 값을 붙입니다. 이전 구간과의 차이에 ZigZag와 unsigned LEB128 인코딩을 적용합니다. 첫 구간의 기준값은 모두 0입니다. 필드 순서는 [fps_schema.py](fps_schema.py), 복원과 검증은 [record.py](record.py), 기록은 [fps_test.c](../../carplay-core/core/fps_test.c)에서 확인할 수 있습니다.
