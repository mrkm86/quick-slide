# 台本（`--script`）の書き方

台本は JSON 1 枚。`slides` に、型を選んで中身を書く。ここは、前からある台本の口（[`script.md`](script.md)）が読む形の正本。使えるキーは `scripts/script_io.py` が決める。
新しく作る資料は、資料のフォルダ（`deck.json`）で作る（[SKILL.md](../SKILL.md)）。

この台本は、もともと図解のエンジンと共通だった。**1 枚の絵として描くので、置き場所・大きさ・文字数・クリックの細かい決まり（px・行数・「rc=2」・段の数）は、目安として読む。** 止まるのは、型・キー・必須の中身・画像の枠が正しくないときだけ（[`intake.md`](intake.md)）。

- 見出しは主張で書く。1 枚で言うことは 1 つ。数字には母集団と単位を付ける
- 改行は文字の中の `\n`。強める所は `**語**`（1 枚に 1〜2 か所まで）

## 一番外

| キー | 必須 | 中身 |
|---|---|---|
| `title` | | 資料の名前（HTML の title。無ければ台本のファイル名） |
| `theme` | | テーマの名前（`default`・`forest`・`warm`）か YAML のパス（台本からの相対でよい）。`--theme` が優先 |
| `mode` | | `talk`（話す資料・既定）か `handout`（配る資料） |
| `footer` | | 中身の型の左下に毎枚出す文字（会社名・資料名・「社外秘」など） |
| `page_numbers` | | ページ番号を中央下に出すか（既定 `false`。2026-10-06 から。ロゴは角に置くので重ならない） |
| `outline` | | 読み飛ばす（前の版の構成の型の名前。ADR 0004 でやめた。書いてあっても止めない） |

## 1 枚に共通のキー

| キー | 中身 |
|---|---|
| `type` | 型の名前（下の一覧）。**必須** |
| `talk` | 話す台本（文字の配列）。PPTX のノートに入る |
| `headline` | **主張の見出し。`cover`・`section`・`quote`・`agenda` のほかの型では必須**（`cover`・`section`・`quote` には書けない。`agenda` は省ける） |
| `kicker`・`sub` | 小さな名札・リード文。`cover`・`section` には書けない。`sub` は `statement`・`photo`・`quote` にも書けない |
| `source`・`footnote` | 出典・注記／脚注の 1 行。`cover`・`section`・`photo` には書けない |
| `takeaway`・`takeaway_icon` | 中身の下に置く結論の 1 行と、その頭のアイコンの名前。書けるのは `cards`・`flow`・`compare`・`bullets`・`timeline`・`summary`・`kpi`・`bar-chart`・`line-chart`・`table`・`matrix`・`equation`・`hub`・`pairs`・`deflist`・`steps`・`layers`・`free` |
| `_visual`・`_layout`・`_characters` | 描き方の注文・持ち込みのレイアウト・出すキャラ（[`intake.md`](intake.md)） |
| `role`・`transition`・`steps`・`fx`・`id`・`overlays` | 書いてあっても止めないが、使わない |

## 型の一覧

| 型 | いつ使うか |
|---|---|
| `cover` | 表紙。資料の題と、誰がいつ出したか。`layout: hero` で写真を全面に、`graphic` で写真の代わりに図形で飾る |
| `agenda` | 目次。話の順番を先に見せる（2〜6項目）。章の頭で `highlight` を付けて再掲もできる |
| `section` | 章扉。話の区切りを明確にする。`layout: graphic` で写真の代わりに図形で飾る |
| `statement` | 一番言いたいことを1文で大きく言う（結論・まとめ） |
| `summary` | 冒頭で結論1文と、それを支える根拠2〜3を1枚で見せる（エグゼクティブサマリー・ハイライト・稟議の要旨）。`layout: lead` で1つ目の根拠を左に大きく置く |
| `big-number` | 1つの数字で状況を言い切る（＋補足の数字2〜3） |
| `kpi` | 同格の数字を3〜4個並べ、前年比などの増減を添える（業績・週次の指標・効果の目標） |
| `cards` | 並列の要点 2〜4（ルール・特長・選択肢）。`layout: lead` で `accent` の1枚を左に大きく置く |
| `flow` | 順序のある3〜5段（課題→原因→解決→効果・手順） |
| `compare` | 2つを並べて違いを見せる（いま／これから・A案／B案） |
| `bar-chart` | 数の大小・少ない時点の推移を見せる（2〜8本） |
| `line-chart` | 推移を線で見せる（3〜12 時点・1〜3本。月次の推移・トラクション・試行の前後） |
| `table` | 複数の観点で比べる・一覧を見せる（2〜5列・1〜7行）。上に数字のカードの帯（`summary`）も置ける |
| `bullets` | 箇条書き 2〜5（お願い・要点）。右に写真も置ける |
| `timeline` | 時期と出来事（計画・ロードマップ・経緯 3〜6） |
| `photo` | 写真や絵を大きく見せ、主張を重ねる（全面・左右・上の横長の帯。左右は写真の幅を 1/2・2/5・1/3 から選ぶ） |
| `quote` | 誰かの言葉で語らせる（お客様の声・現場の声）。`layout: full` で写真の上、`portrait` で人物の写真を脇に |
| `gallery` | 写真を2〜4枚並べて見せる（現場・事例）。`layout: collage` で主役1枚＋脇2枚。各枚に短いキャプション |
| `figure` | スクリーンショット・図面・地図など、**端を切ると意味が変わる画像**を切らずに見せる |
| `annotate` | 写真や図の**決まった場所を指して説明する**（番号の丸印＋横に番号つきの説明） |
| `team` | 体制や人を、写真（無ければ頭文字の丸）・名前・役割で並べる（2〜6人） |
| `matrix` | 2×2 で位置づける（選択肢の比較・優先度・競合の位置） |
| `closing` | 締め。次の一手（1〜4）と連絡先 |
| `equation` | 式で言い切る（A＋B＋C＝D・構成要素とその結果）。要素2〜4と答え |
| `hub` | 中心と周り（司令塔と道具・1つの仕組みと関わる人や部品 3〜6） |
| `pairs` | よくない例 → よい例 を 2〜4 組（直し方・やり方の違い） |
| `notice` | 補足・注意・決まりごとを、種類（お知らせ・完了・注意・重要）つきの枠で 1〜4 個（DADS の注釈ブロック） |
| `deflist` | 用語と説明・項目と内容の対を、左右 2 列で 3〜8 行（DADS の説明リスト）。比べるなら `table` |
| `steps` | 手順の進み具合（済・いま・これから）を、番号の丸と札で見せる。横 3〜5 段・縦 3〜6 段（DADS のステップナビゲーション）。順番の説明だけなら `flow` |
| `layers` | 構成図。層（1〜3 段）に箱（1〜4 個）を並べ、箱と箱を矢印でつなぐ（システムの構成・データの流れ・役割分担） |
| `free` | 自由なページ。見出しの下の「中身の箱」の中を、そのページの中身に合わせて組む。書き方は下 |

## 型ごとのキー（★は必須）

| 型 | キー（★は必須） |
|---|---|
| `cover` | `title`★（3行まで）・`label`（題の上の小さな文字）・`subtitle`（2行）・`meta`（日付・組織など文字か3つまでの配列）・`image`・`layout`（`split`＝右の 880×1080 に写真・既定／`hero`＝全面の写真／`graphic`＝右の 880×1080 をテーマの色の図形で飾る。image は書かない）・`motif`（graphic の図柄: `circles`＝重なる円・`grid`＝点の格子と四角・`bands`＝斜めの帯・`blocks`＝色の面の組み合わせ。省くと資料の題で決まり、資料の中でそろう）・`text_side`（hero の文字の側 `left` 既定・`right`）・`tone`（hero の幕 `light`＝明るい幕に濃い文字・既定／`dark`＝暗い幕に白い文字） |
| `agenda` | `headline`（省くと「本日お話しすること」）・`items`★（文字か `{title, note}`・2〜6）・`highlight`（強める項目・1から） |
| `section` | `title`★・`subtitle`・`number`（省くと章扉の通し番号）・`label`（「CHAPTER」など）・`image`（あれば右半分に写真、無ければ左に主役の色の帯）・`layout`・`text_side`・`tone`・`motif`（cover と同じ。`hero` で全面の写真、`graphic` で右半分を図形で飾る） |
| `statement` | `headline`★（主張・3行まで）・`body`（補足・3行）・`kicker` |
| `big-number` | `value`★（数字の文字）・`unit`（単位）・`label`（説明・2行）・`note`・`side`（`{value, text}`・0〜3） |
| `cards` | `items`★（`{label, title★, body, accent, image, icon, badge}`・2〜4）・`layout`（`row`＝横に並べる・既定／`lead`＝主役の1枚を左に大きく置く。`accent: true` の 1 枚）。`accent: true` の1枚を強める（頭に札「注目」が付く。`badge` でその語を替える）。`image` はカードの上に 16:9 で、書くなら全部のカードに |
| `flow` | `items`★（`{label★, title, body, accent, badge}`・3〜5）。`label` は矢羽根の中の短い語（「課題」）。既定で最後の段を強める（濃い面と太い輪郭。`badge` を書けば、その段の頭に札が付く） |
| `compare` | **比べるだけで変化ではないときは `arrow: false`・`accent: none`。** `left`★・`right`★（`{label, title, points: [文字…], image, badge}`・points は5つまで。強める側の頭に札「注目」が付く（`badge` でその語を替える）。`image` は列の上に 16:9 で、書くなら両方に＝ビフォー・アフター）・`accent`（`right` 既定／`left`／`none`）・`arrow`（既定 true） |
| `bar-chart` | `bars`★（`{label★, value★（0以上の数）, highlight, display, tone}`・2〜8。`tone` は `good-strong`・`good`・`good-soft`（良い側の濃い・中・淡）／`warn`／`bad`／`neutral`。`neutral` と省略は今の灰。色は棒と値の文字に付き、`label` は必ず出る。`highlight` と同時なら色は `tone`・強調はラベルの太字だけ。有彩色の `tone` で値が 0 の棒は、軸の上に高さ 16px の短い帯（0 の札）で残る。量の高さではない）・`unit`（値の後ろに付ける）・`max`（軸の上限）・`note`（グラフの注記）・`callout`（`{value, text}` 右に要点） |
| `table` | `columns`★（2〜5）・`rows`★（各行は columns と同じ数・1〜7行）・`highlight`（強める列・1から。色の地に加えて、太い縦の罫と太字で示す）・`widths`（列の幅の比。省くと、列ごとに一番長いセルの幅から決める）・`align`（列ごとの揃え。columns と同じ数の配列で、値は left / center / right。見出しの行も同じ揃え。省略すると 1 列目 left。ほかの列は、全部のセルが全角8字までなら center・長い文が入る列は left。数の列は right にすると桁がそろう）・セルは文字・数のほかに `{"text": "20日", "tone": "warn"}`（`text` 必須・`tone` は `good` / `warn` / `bad`。淡い地＋濃い文字。見出しの行 `columns` には書けない。しきい値の判定は台本を書く側で行い、エンジンは色を付けるだけ）・`dim_rows`（薄くする行の番号の配列・1から。見出しの行は数えない。文字を `muted` にする。`tone` を書いたセルでも薄くするほうが優先で、地も付かない。1列目・`highlight` の列の太字は残る。重複はまとまる）・`legend`（色の凡例。1〜4 項目の `{tone, text}`・どちらも必須。`tone` は `good` / `warn` / `bad` / `dim`（`dim` は `dim_rows` の薄い行）。表の下に「色見本＋説明」を1行で並べ、`source` はその下。1行に入らなければ rc=2。書いていない色を載せてもよい）。**色だけで意味を伝えない:** `tone`・`dim_rows` を使うときは `legend` で色の意味を文字でも書く（`source` は出典・注記に使う）。`legend` は `table` だけ）・`summary`（見出しと表の間の数字のカードの帯。**1〜4 枚**で、各カードは `kpi` の `items` と同じ `label`★・`value`★・`unit`・`delta`・`trend`・`note`・`tone`・`group`・`reference`（意味も見た目も `kpi` と同じ）。`accent`・`badge` は使えない。幅は本文の幅を枚数で等分（間は溝）。カードの高さの上限は 384px と使える高さの小さいほう。入らなければ全部のカードの文字を同じだけ小さくし、それでも入らなければ rc=2。表・`legend`・`source` はその下に組み、残りの高さに入らなければ rc=2。**2 クリック**: カードが1クリック目に順に出て、表と `legend` が2クリック目。`summary` を書かない表は1クリック。**`summary`・`legend`・`source`・`takeaway` を併用すると、内容によって表の行がかなり限られる**（帯・凡例・source・結論の帯が高さを使うため）。明細が多いときはページを分ける。入らなければ rc=2 で、縮める所を言う） |
| `bullets` | `items`★（文字か `{title, body, icon}`・2〜5。icon は書くなら全部の項目に）・`image`（脇に写真）・`side`（写真の側 `right` 既定・`left`）・`split`（写真の幅 `1/3` 既定＝格子の4列 528・`2/5`＝5列 672・`1/2`＝6列 816） |
| `timeline` | `items`★（`{when★, title★, body}`・3〜6）・`current`（今の時期・1から。札「いま」と二重の丸で示す） |
| `photo` | `image`★・`headline`★・`hide_text`（`layout: full` だけ。true で画像だけの扉絵。下を見る）・`layout`（`full` 既定／`left`／`right`／`band`＝上に横長の写真の帯 1920×480、下に見出しと本文。下の文字・ページ番号も出す）・`split`（left・right の写真の幅 `1/2` 既定＝960・`2/5`＝768・`1/3`＝640）・`kicker`・`body`・`caption`（写真の出典） |
| `quote` | `quote`★（4行まで）・`by`（誰の）・`position`（肩書き。`role` は章の ID に使う）・`kicker`・`layout`（`plain` 既定／`full`＝全面の写真に一様な暗幕を敷いて白い文字。帯・ページ番号は出さない／`portrait`＝左に人物の丸い写真）・`image`（full・portrait で必須） |
| `gallery` | `items`★（`{image★, caption}`・2〜4）。枠は全部同じ大きさ（縦横比は枚数で決まる。2:3 より縦長にしない）・`layout`（`row` 既定／`collage`＝3枚を大1枚（左は格子の 7 列）＋小2枚（5 列）） |
| `annotate` | `image`★・`items`★（`{x★, y★（0〜100 の %）, title★, body}`・1〜6）・`fit`（`cover` 既定＝枠いっぱいに切り抜き、% は枠に対して／`contain`＝切らずに縮め、% は描いた画像に対して）。画像は左の格子の 8 列（1104 幅）、説明は右。印と説明は同じクリックで1つずつ |
| `figure` | `image`★（`object-fit: contain` で縮めて全体を見せる。余りは地の色）・`caption`（図のすぐ下に1行） |
| `closing` | `items`（次の一手 `{title, body}`・0〜4。**番号の丸は型が付けるので、題に「1.」と書かない**）・`contact`（文字・配列・`{label, name, lines}`。文字は 1 行ぶんだけ。組織名・担当・連絡先のように長ければ `{name, lines: [...]}` に分ける）。どちらかは必須・`image`（右に写真 768×1080。次の一手と連絡先は左に縦に積む。ページ番号は出さない） |
| `summary` | `headline`★（結論）・`points`★（`{title★, body, value}`・2〜3）・`label`（根拠の番号の前の語。既定「根拠」）・`layout`（`row`＝横に並べる・既定／`lead`＝1つ目の根拠を左に大きく置く）。`kicker` は省くと「結論」 |
| `kpi` | `items`★（`{label★, value★, unit, delta（前年比など。淡い地の札になる）, trend（up・down・flat → ▲▼→）, tone（good・bad・neutral。増減の札の色）, note, accent, badge, group}`・3〜4。accent の指標の頭に札「注目」が付く）・`image`（上に現場の写真の帯 1920×296。見出しと数字はその下）。`tone` を省くと trend から決まる（up＝good 緑・down＝bad 赤・flat と trend なし＝neutral 灰）。増えるほど悪い数字（滞留日数など）は `tone: bad` で上書きする。▲▼→ は trend のまま変わらない（色だけで示さない）。`delta` が無ければ札は出ない。`group` は `{label★, tone★}`: カードの種類分けで、tone は `a`（緑系）・`b`（橙系）・`c`（青系）。どれもテーマを変えても同じ色。同じ group のカードは同じ淡い地と枠・同じ札（label は全角6字くらいまで）になる。**札は必ず出る**。評価の良し悪しとは関係がない。group を書かないカードはいつもの面のまま（一部のカードだけに書いてよい）。`accent` と `group` は同時に書けない（rc=2）。`reference` は `true` だけ（それ以外の値は rc=2）: 主役ではなく参考として並べた数字のカードで、退いた灰の地・点線の枠・一段薄い文字（ラベル・数字・単位）・頭の札「参考」（語は固定で `badge` では替えない）で出る。参考のカードの増減の札は `tone`・`trend` によらず灰で、▲▼→ は `trend` のまま。`accent`・`group` とは同時に書けない（rc=2。どちらも札を出すため）。全部のカードを参考にしてもよく、主役のカードと混ぜても数字の上端がそろう。3枚のときはカードが使える高さいっぱいに伸び、中身は縦の中央に並ぶ |
| `line-chart` | `labels`★（横軸の時点・3〜12）・`series`★（`{name, values★（labels と同じ数）, highlight}`・1〜3。2本以上は `name` 必須。線は点の形（丸・四角・ひし形）と線種（実線・破線・点線）を台本の順に変え、線の端に名前と最後の値を出す。名前が長くて入らないときだけ凡例）・`unit`・`min`（既定 0。負の値があれば必須）・`max`（省くと切りのよい上限）・`note`・`callout`（`{value, text}`）・`value_labels`（`all`／`last`／`none`。既定は1本で8時点までなら all、ほかは last） |
| `team` | `members`★（`{name★, role, note, image, initials}`・2〜6）。`image` が無ければ `initials`（省くと名前の1文字目）の丸。5〜6人は3人ずつ2段 |
| `equation` | `items`★（`{title★, body, icon}`・2〜4）・`result`★（`{title★, body, icon}`・答え。主役の色で塗った箱。`body` は札になる）。見出しは大きく出る |
| `hub` | `center`★（`{title★, body, icon}`・中心の丸）・`items`★（`{title★, body, icon, tag}`・3〜6。左右に分けて並べ、中心と線でつなぐ。title・body・tag はそれぞれ1行）。見出しは大きく出る |
| `pairs` | `items`★（`{label★, before★, after★, icon}`・2〜4。label は何の話か・before はよくない例・after はよい例。どれも短く）・`bad_label`（既定「NG」）・`good_label`（既定「OK」）。札には×・チェックのアイコンが付く。見出しは大きく出る |
| `notice` | `items`★（`{kind, label, title★, body, points}`・1〜4）。`kind` は `info`（お知らせ・既定）／`success`（完了）／`warning`（注意）／`error`（重要）で、アイコン・種類の語・枠の色が決まる（`label` を書けばその語）。`points` は短い箇条（4つまで）。`label_style`（ページの直下）は `icon`（アイコン＋語の行・既定）か `chip`（頭の行をアイコンでなく kind の色の札にする。語は残る）。4個のときは枠の余白と文字を詰めるので、題は1〜2行・本文は短く。1つずつクリックで出る。見出しの下に枠を縦に並べる |
| `deflist` | `items`★（`{term★, body★, icon}`・3〜8）。左に用語（太字）・右に説明。用語の列は格子の 3 列（長ければ 4 列）で固定。`icon` は書くなら全部の行に。1行ずつクリックで出る |
| `steps` | `items`★（`{title★, body, state}`・横 3〜5・縦 3〜6）・`current`（いま何段目か・1から。それより前が済・後ろがこれから）・`layout`（`row` 既定＝横／`column`＝縦）。`state`（`done`＝済・`current`＝いま・`todo`＝これから）を段ごとに書けば `current` より優先。どちらも無ければ rc=2。状態は丸の形（済は塗り・いまは二重の輪・これからは白に枠）・札の語・線（済は実線・これからは破線）で示す。1段ずつクリックで出る |
| `layers` | `rows`★（`{label, items★}`・1〜3 段。上から順。`label` は層の名前）・`items`（`{id★, title★, body, label, icon, accent, col}`・1 段に 1〜4 個。`id` は箱の名前で、このページの中で重ならない文字。`col` は列の番号（1〜4）で、省くと並び順。段をまたいで同じ `col` の箱は縦にそろう）・`links`（`{from★, to★, label, both, accent}`・0〜8 本。`from`・`to` は箱の `id`。つなげるのは、同じ層の隣どうし（横）と、隣の層の箱（同じ列なら縦・違う列なら鉤の手）だけ。層をまたいで飛ばす・間の箱をまたぐ矢印は rc=2。`label` は矢印の名札。`both: true` は両向き。`accent: true` の箱と矢印は差し色の太い枠・太い線）。箱が1クリックでまとめて出て、矢印と名札はそのあとに続けて出る（クリックは1）。アイコンは箱の幅が 400px 以上のときだけ付く |
| `free` | `body`★（中身の箱に置く HTML。書き方は下）・`kicker`・`headline`★・`sub`・`source`・`footnote`・`takeaway` |
| `matrix` | `x`★・`y`★（`{label★, low, high}`）・`items`★（`{label★, x★, y★（0〜100）, accent}`・1〜8。accent の点は二重の輪。名前どうし・区切り線との重なりはずらし、置けなければ rc=2＝x・y を離す）・`quadrants`（`{title, body}` を 左上・右上・左下・右下 の順に4つ）・`focus`（淡く塗る象限・同じ順で1〜4）・`callout`（`{title, text}` 右に要点） |

`free` の `body` は、中身を HTML で書いたもの。絵では、書いてある文字と並びを読んで描く。

## 画像の枠

`image`（`members[].image` なども）は、ファイルのパスか、次の形で書く。

| キー | 中身 |
|---|---|
| `path` | ローカルのファイルのパス（台本からの相対か絶対）。png / jpg / webp。URL（`https:`・`data:`）は rc=2 |
| `prompt` | 何を描くか（画像生成への指示）。画像だけを別に描くことはなく、ページの絵を描く指示に「この位置に描く絵」として入る |
| `focus`・`alt` | 書いてあっても止めないが、使わない |
| `labels` | **絵で描く図解**にするときに書く。図の中に描く文字の並び（1〜30 個・1 つ 30 字まで）。`prompt` と一緒に書く。ページの絵の中に、その文字も描かせる |

`path` が無ければ、`<台本のフォルダ>/images/s{NN}-{枠の名前}.png` を探す（`NN` は何枚目か。枠の名前は `image`・`image1`・`item1`・`left`・`member1` など。.jpg・.webp も見る）。

文字を載せず、画像だけを全面に敷くページは `photo` の `layout: full` に `hide_text: true` を書く（幕も文字も出ない）。**`headline` は書く**（ページの名前として一覧・版の履歴に残る。画面には出ない。元の題があれば変えない）。出典が要るときは `caption` を書く（右下に小さく出る）。表紙を画像だけにしたいときも、1 枚目をこの `photo` にする（`cover` は題が要る）。ピッチ（image-slide）でも同じ意味で、文字の無い絵を描く（出典だけ右下に小さく）。

## テーマ（`--theme` の YAML）

`background`・`ink`・`primary`（必須）と、`accent`・`muted`・`surface`・`font`・`font_files`（任意）。`primary` は主役の色、`accent` は差し色（書かなければ `primary` と同じ）。見本は `themes/`。
