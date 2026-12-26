# 保守の手引き

利用者向けの説明は [README](README.md)・[SKILL.md](skills/quick-slide/SKILL.md)。ここは保守する人が、見せ方の要望をどう扱うかを書く。
テスト・公開リポジトリの決まりは [AGENTS.md](AGENTS.md)。何を持ち、何をモデルに任せるかは [core/PRINCIPLES.md](core/PRINCIPLES.md)。

## 見せ方の要望の扱い

ページは自由な HTML なので、足りない見せ方は、まずそのページにそのまま書く。芯に入れるのは、次のものだけ。

| 要望の中身 | 扱い |
|---|---|
| 検査の見落とし・誤った指摘、書き出しの崩れ、色や字の導出の誤り | 芯を直す。Issue にする（[ひな形](.github/ISSUE_TEMPLATE/presentation-request.yml)） |
| 組み方・好み（凡例の数・色の濃さ・配置） | 使う側で書く。芯には入れない |

Issue・PR・コメントにも、人名・社内の名前・顧客や他製品の名前を書かない（公開リポジトリ。AGENTS.md の「最初に守ること」）。
