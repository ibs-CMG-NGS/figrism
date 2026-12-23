# 원고를 그림과 대조하기

원고는 그림을 끊임없이 가리킵니다. Fig. 1b의 개수, 패널, 참고문헌이 그렇습니다. 그림을 다시 빌드하거나 번호를 바꾸거나
은퇴시키면 이 참조가 낡지만, 글만 봐서는 알 수 없습니다. `figrism manuscript check`는 참조를 하나씩 찾아봅니다.
`figrism manuscript preview`는 숫자를 채운 사본을 만듭니다.

이 명령은 **글이 아니라 참조를** 점검합니다. 결과가 무엇을 뜻하는지, 문장이 그림의 `claim_boundary`를 넘지 않는지는
저자가 판단합니다.

## 글 쓰기

원고는 `docs/manuscripts/<topic>/`에 마크다운 파일로 둡니다. `<topic>`은 스토리라인의 이름입니다.

```
docs/manuscripts/dose-study/
  outline_results.md
  02_results/R01_response.md
  references.bib
  00_topics/              # 문헌 메모: 점검하지 않음
```

결과는 그림 legend와 같은 방법으로 가리킵니다.

```markdown
The treatment raised {n_up:,} genes (Fig. 1b), as reported before [@lee2020].
```

- `{n_up:,}`는 분석 스크립트가 `figrism.claims.record`로 기록한 숫자입니다. 콜론 뒤는 파이썬 형식입니다: `{share:.0%}`,
  `{p:.2g}`. 표도 숫자를 기록할 수 있습니다(아래).
- `Fig. 1b`, `Figs. 1–3`, `Supplementary Fig. S1a, b`, `Table 1`은 스토리라인에서 찾습니다. 패널 글자는 그림 spec에서
  찾습니다(`Panel b: ...`로 시작하는 설명).
- `[@lee2020]`은 `references.bib`의 키입니다.

## 표의 숫자 기록하기

표에만 있는 숫자는 그 표를 만드는 스크립트가 기록합니다.

```python
from figrism import claims

claims.record("n_lines", len(rows), source="rows of the table")
out.to_csv(path, index=False)
claims.save_table(path)
```

`save_table`은 CSV 옆에 `<표 이름>.claims.json`을 쓰고 표의 체크섬을 함께 남깁니다. 점검 명령은 스토리라인의 `tables:`에
`file:`로 적힌 표마다 이 파일을 읽습니다. 파일이 없어도 괜찮습니다. 그 표의 숫자를 모를 뿐입니다.

## 점검하기

```bash
figrism manuscript check dose-study
```

| 결과 | 수준 | 할 일 |
|---|---|---|
| `claim-missing` | 오류 | 스토리라인의 어느 그림이나 표도 이 숫자를 기록하지 않습니다. 이름이 틀렸거나 그림이 은퇴했습니다 |
| `claim-conflict` | 오류 | 두 그림이나 표가 같은 이름에 다른 값을 기록합니다. 하나의 이름을 바꿉니다 |
| `table-claims-stale` | 오류 | 숫자를 기록한 뒤에 표가 바뀌었습니다. 표 생성 스크립트를 다시 실행합니다 |
| `claim-format` | 오류 | 형식이 값과 맞지 않습니다 |
| `claim-unformatted` | 경고 | 소수점 아래가 모두 찍힙니다. 형식을 붙입니다 |
| `figure-missing`, `table-missing`, `panel-missing` | 오류 | 스토리라인에 없는 것을 인용합니다 |
| `reference-missing`, `reference-duplicate`, `reference-open` | 오류 | 키가 `.bib`에 없거나, 두 번 있거나, `verified`·`locked`로 표시한 파일에 아직 확인되지 않은 문헌이 있습니다 |
| `forbidden-text` | 오류 | 출판하면 안 되는 글입니다(아래) |
| `figure-project`, `front-matter` | 오류 | 스토리라인 그림의 프로젝트가 없거나, 파일의 front matter가 올바른 YAML이 아닙니다 |
| `figure-not-built` | 경고 | 이곳에 빌드 기록이 없어 숫자를 알 수 없습니다. 빌드합니다 |
| `figure-uncited`, `table-uncited` | 경고 | 스토리라인에 있지만 글에서 인용하지 않습니다 |
| `panel-uncited` | 참고 | 글자로 인용한 적이 없는 패널입니다 |

오류가 있으면 종료 코드 1로 끝납니다. `--numbers`는 손으로 친 숫자 중 결과처럼 보이는 것을 나열합니다(어림으로 가립니다).
`--json`은 스크립트에 쓸 결과를 냅니다.

숫자는 각 그림의 마지막 빌드와 각 표 스크립트의 마지막 실행에서 옵니다. 빌드가 낡았는지는 `figrism status`가 알려 줍니다.

옛 그림 번호를 적어 둔 기록 같은 작업 메모는 점검에서 뺄 수 있습니다.

```markdown
<!-- check: off -->
This was Fig. 7 before the merge.
<!-- check: on -->
```

front matter, 주석, 코드 블록, `인라인 코드`는 글로 보지 않습니다.

## 숫자를 채워서 읽기

```bash
figrism manuscript preview dose-study
```

사본을 `outputs/manuscripts/dose-study/preview/`에 씁니다. 값이 없는 숫자는 굵게 표시합니다. 옆의 `claims.csv`는 숫자마다
그것을 기록한 그림이나 표를 적은 표입니다. 고칠 때는 미리보기가 아니라 원고를 고칩니다.

## 설정

폴더 이름이 스토리라인과 같고 위의 구조를 따르면 설정이 필요 없습니다. 아니면 폴더에 `manuscript.yaml`을 둡니다.

```yaml
storyline: dose-study                 # docs/storylines/<name>/storyline.yaml
files: ["manuscript.md"]              # 글, 읽는 순서대로 (기본: outline*.md, 그다음 01_*/ ~ 99_*/)
bibliography: references.bib          # 이 폴더 기준
forbidden:                            # 글에 나오면 안 되는 정규식
  - pattern: 'M-\d{4}'
    why: "internal animal ID; name the group instead"
```

저장소의 다른 곳에 둔 원고는 폴더로 부릅니다: `figrism manuscript check docs/paper`.

[MCP](ai_agents.md)로 연결한 AI 에이전트는 같은 명령을 `figrism_manuscript_check`, `figrism_manuscript_preview`로 씁니다.
