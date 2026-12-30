# 上流（open-slide）の更新を取り込む

`open-slide/` は、[open-slide](https://github.com/open-slide/open-slide) の `packages/core` を `git subtree` で
取り込んだもの。いま入っているのは `@open-slide/core@2.6.0`（コミット `f6fbfe2424429b030f761a2e2cea269550c639cf`、
切り出した結果 `89040a88d66e035e8a0ed553efddfbb613409615`）。決まりは
[`adr/0062-open-slide-in-this-repo.md`](adr/0062-open-slide-in-this-repo.md)。

## 守ること

- `upstream` は**取得専用**。push 先は無効にする
- **このリポから上流へ PR を出さない。** 本家への PR は、別の個人のアカウントの fork から出す
- 取り込みを含むブランチは **rebase しない**。PR は **merge commit** で入れる（squash・rebase のマージはしない。
  次の取り込みの起点が失われる）

## このリポで当てた直し

`open-slide/` の中で上流と違うのは、次のファイルと、足した `LICENSE`・`LICENSE.third-party.md`・作り直した `dist/`。
理由の元は [`adr/0066-quick-slide-open-slide-brand.md`](adr/0066-quick-slide-open-slide-brand.md)。直しを足す・外すときは、
この表・ADR 0066・`tests/test_open_slide_dist.py` の `CHANGED` をそろえる。

| ファイル（`open-slide/` から） | 何を | なぜ |
|---|---|---|
| `src/app/index.html` | 初期のタブの題を Quick Slide にする | 画面を Quick Slide の名前で配る |
| `src/app/lib/use-document-title.ts` | 開いたあとのタブの題を Quick Slide にする | 同上 |
| `src/app/favicon.svg` | タブのアイコンを差し替える | Quick Slide の印にする |
| `src/app/favicon.ico` | タブのアイコン（ICO）を差し替える | 同上 |
| `src/app/assets/open-slide.svg` | 画面のロゴを差し替える（ファイル名は変えない） | 同上 |
| `src/locale/en.ts` | 画面に出る名前を替え、エージェント無効の文から設定ファイル名を外す | 画面に上流の名前を出さない |
| `src/locale/ja.ts` | 同上 | 同上 |
| `src/locale/es.ts` | 同上 | 同上 |
| `src/locale/zh-cn.ts` | 同上 | 同上 |
| `src/locale/zh-tw.ts` | 同上 | 同上 |
| `src/app/components/sidebar/sidebar-footer.tsx` | 更新のカード・「新機能」の入口・更新の確認を外し、由来の 1 行を足す | 版の更新は Quick Slide の更新だけで行う。由来は示す |
| `src/app/components/command/command-menu.tsx` | 更新と「新機能」のコマンドを外す | 画面から `open-slide` を更新させない |
| `src/app/app.tsx` | 「新機能」の画面を外す | 同上 |
| `src/vite/api-plugin.ts` | 更新の API を登録しない | 同上 |

## 手順

作業は main から切ったブランチ（または `git worktree`）で、変更が無い状態から始める。
上流は、浅くしない clone を一時フォルダに作る。

### 1. 上流を取得専用にする

このリポの clone に `upstream` を持つ場合は、次のとおり。

```bash
git remote add upstream https://github.com/open-slide/open-slide
git remote set-url --push upstream DISABLED
git remote get-url --push upstream      # DISABLED と出ることを確かめる
gh repo set-default mrkm86/quick-slide  # PR・Issue の既定の宛先をこのリポにする
```

`gh` の呼び方は各自の運用に従う。

`.git/config` は worktree どうしで共有される。remote を足したくないときは、下の一時 clone だけを使う。

### 2. 同じ切り出しをする

```bash
work=$(mktemp -d)
git clone https://github.com/open-slide/open-slide "$work/upstream"
git -C "$work/upstream" tag -l '@open-slide/core@*' --sort=-v:refname | head -5
ref='@open-slide/core@X.Y.Z'            # 取り込むタグ（この行だけ書き換える）
upstream_commit=$(git -C "$work/upstream" rev-parse "$ref^{commit}")
git -C "$work/upstream" subtree split --prefix=packages/core -b core-split "$ref"
split=$(git -C "$work/upstream" rev-parse core-split)
git -C "$work/upstream" merge-base --is-ancestor 89040a88d66e035e8a0ed553efddfbb613409615 core-split && echo "前の切り出しの先にある"
```

同じ分割をやり直すと同じ SHA になる（2.6.0 なら `89040a88…`）。前の切り出しは、新しい切り出しの祖先になる。

**取り込む前に**、当てている直しを控える（手順 5-2 で比べる。`$OLD` は、いま入っている版を切り出した木で、下は 2.6.0 の値）。

```bash
OLD=89a5e1aef2304059f08a1c9e02296b5e4b0fc73d
git diff "$OLD" HEAD:open-slide -- src > "$work/ours.patch"
```

### 3. 取り込む

```bash
git fetch --no-tags "$work/upstream" core-split
git subtree merge --prefix=open-slide --squash "$split" \
  -m "open-slide の core を更新する: ${ref}（コミット ${upstream_commit}）"
git show -s --format=%B HEAD^2          # git-subtree-split が $split であること
git -C "$work/upstream" show "$ref:LICENSE" | diff - open-slide/LICENSE
```

`-m` はマージのコミットにだけ付く。squash のコミットの本文（`git-subtree-split` の行）は直さない。
最後の行は、上流の根の `LICENSE`（切り出しに含まれない）が変わっていないかを見る。差が出たら写し直し、
`THIRD-PARTY-NOTICES.md` の著作権表示も直す。

差の有無にかかわらず、毎回 `THIRD-PARTY-NOTICES.md` の版・タグ・コミットと、このファイルの冒頭の
「いま入っているのは」を直す。版が変わったら、`core/slidecore/open_slide_workspace.py` の `CORE_VERSION` も
`open-slide/package.json` にそろえる（導入は、合わないと止まる）。

### 4. ぶつかったとき

このリポで `open-slide/` の中を直していて、上流も同じ所を変えていると、ふつうのマージの衝突になる。
ファイルを直して `git add` し、`git commit` する。こちらの直しの意図を残し、上流の新しい形に合わせる
（直している所とその理由は [`adr/0066-quick-slide-open-slide-brand.md`](adr/0066-quick-slide-open-slide-brand.md)）。
`dist/` の衝突は直さない。どちらかを選んで進め、次の作り直しで置き換える。やめるときは `git merge --abort`。

### 5. 切り出した物との差を確かめる（dist を作り直す前に）

```bash
git diff --name-status "$split^{tree}" HEAD:open-slide -- . \
  ':(exclude)LICENSE' ':(exclude)LICENSE.third-party.md' ':(exclude)dist'
```

このリポで足した `LICENSE`・`LICENSE.third-party.md`・`dist/` を除いた差が出る。出てよいのは、
[`adr/0066-quick-slide-open-slide-brand.md`](adr/0066-quick-slide-open-slide-brand.md) の「直したファイル」だけで、どれも `M`。
ほかの行が出たら、取り込みで混ざった変更なので原因を調べる。上流が新しく足した画面の文に `open-slide` の名前や
更新の入口があれば、同じ方針で直して ADR に足す。切り出した木の値は、`tests/test_open_slide_dist.py` の
`UPSTREAM_TREE` にも書いてあるので、合わせて直す。
`HEAD:open-slide` はコミットした中身なので、この時点の `dist/` は前の版のもの（作り直してもコミットするまで変わらない）。

2.6.0 の切り出した木は `89a5e1aef2304059f08a1c9e02296b5e4b0fc73d`。取り込んだ直後は
`git rev-parse HEAD:open-slide` がこの値になる。この木は squash コミットの木なので、どの clone にもあり、
上流を取り直さずに `git diff-tree -r --name-status 89a5e1aef2304059f08a1c9e02296b5e4b0fc73d HEAD:open-slide` で確かめられる
（出るのは、足したファイルの `A` と、直したファイルの `M`、作り直した `dist/`）。

上流の履歴が入っていないことは、取り込みのマージの 2 番目の親（squash コミット）で見る。
squash コミットだけが並ぶ（取り込みの回数と同じ数）。

```bash
git log --oneline HEAD^2
```

### 5-2. 直しが残っているかを確かめ、外れたものを当て直す

手順 5 の一覧が上の表と同じことに加えて、直しの行が、手順 2 の末尾で取った控え（`ours.patch`）と同じことを見る。

```bash
git diff "$split^{tree}" HEAD:open-slide -- src > "$work/ours-after.patch"
for p in ours ours-after; do grep -E '^[-+]' "$work/$p.patch" | grep -vE '^(\+\+\+|---)' > "$work/$p.lines"; done
diff "$work/ours.lines" "$work/ours-after.lines" && echo "直しは同じ"
```

差が出たら、上流が同じ所を変えたのか、直しが外れたのかを 1 つずつ見る。一覧から消えたファイルは、直しが丸ごと外れている。
外れたファイルは、控えから当て直す（衝突したら、手順 4 と同じ考えで直す）。

```bash
git apply --3way --directory=open-slide --include="open-slide/src/app/app.tsx" "$work/ours.patch"   # ファイル名は外れたものに
```

当て直したあとは `git diff HEAD -- open-slide` で、まだコミットしていない中身も見る。

**試験で気づける範囲**（`tests/test_open_slide_dist.py` の `FastTests`。14 ファイルを 1 つずつ上流の中身に戻して確かめた）:

- ファイルの直しが丸ごと外れた: 14 ファイルのどれでも `test_only_the_listed_upstream_files_are_changed` が落ちる。
  `dist/` を作り直す前は `test_dist_matches_the_record` と `test_a_change_in_source_or_dist_is_reported` も落ちる。
  言語の 5 つは、`test_no_screen_text_in_the_locales_has_the_upstream_name` も落ちる
- **ファイルの中の一部だけが外れた: 一覧の試験は落ちない。** `dist/` を作り直すと記録の試験も通るようになるので、
  上の行の差で見る。言語のファイルは、上流の名前が戻った行だけは名前の試験が落ちる

### 6. 第三者の表示を見直す

```bash
git diff --name-status --diff-filter=A HEAD^1 HEAD -- open-slide/src
git grep -niE "adapted (from|by)|copied from|based on|ported from|marks from|copyright" -- open-slide/src open-slide/skills open-slide/e2e
```

表示の無い由来は、この grep には出ない（shadcn/ui 由来の部品にも表示は無かった）。`components/ui/` に増えた物と、
`data-slot` を持つ新しい部品は、shadcn/ui の原典と比べる。ロゴや SVG は出どころを確かめる。

増えた部品・素材に第三者由来のものがあれば、`open-slide/LICENSE.third-party.md` に表示を足し、
`THIRD-PARTY-NOTICES.md` の置き場所も直す。

### 7. dist を作り直す

```bash
python3 tools/open_slide_dist.py update   # 作り直して、dist と控え（tools/open_slide_dist.json）を書き換える
git add -A open-slide tools/open_slide_dist.json
python3 tools/open_slide_dist.py check
QUICK_SLIDE_OPEN_SLIDE_E2E=1 bash tests/run.sh -k open_slide_dist
```

`git add -A` は E2E の前にする。`dist` はファイル名が入れ替わり、試験は追跡している一覧（インデックス）と比べる。
上流の `pnpm-lock.yaml` で `tsdown`・`rolldown`・`typescript` の版が変わっていたら、先に
`tools/open_slide_dist.py` の `TOOLS` を合わせる（直した道具と通知も一緒にコミットする）。

### 8. コミットして、全体を確かめる

手順 3・6 で直した `THIRD-PARTY-NOTICES.md`・`docs/UPSTREAM.md`（ほかに直したファイルがあればそれも）は、
先に `git add` して、一緒にコミットする。

```bash
git commit -m "open-slide の dist を ${ref} で作り直す"
git ls-files open-slide | awk '{print length($0)}' | sort -rn | head -1   # パスの長さ（200 文字以内）
```

`AGENTS.md` の「テスト」と `python3 core/audit/audit.py` も通す。push の前の `public_check` が上流の行に当たったら、
例外を足す前に人に確かめる。

## 実際に通した記録（2026-12-30）

新しい使い捨ての複製（`git clone --no-local`）を merge commit で main に入れた形にし、このファイルの `bash` の
ブロックを抜き出して、上から順にそのまま流した。取り込みは複製ごと捨てた。

- 書き換えたのは 2 か所。2.6.0 より新しいタグが無かったので `ref='origin/main'`
  （`9259ebe624c7b0e8fa4b4468e4043ad661456925`。`packages/core` は 13 コミット先、版の表記は 2.6.0 のまま）。
  `gh` は役の名義を指定する呼び方に置き換えた。流す前に、複製の `origin` を GitHub の URL にした
- push 先は `DISABLED`。切り出しは `5adbbc78b380018c05eb6e2f86b802f272cf5075` で、前の切り出しの先にあった
- `git subtree merge` に**衝突は無かった**（こちらは上流の中身を直していないため）。上流の根の `LICENSE` に差は無い
- 切り出した物との差の確認は「上流と一致」。第三者の表示の見直しでは、`src/` に増えたファイルは 12 個。
  由来の表示は grep では増えていなかった（出るのは `provider-logo.tsx` の 1 行だけ）。原典との比較はしていない
- `update` と `check` は成功し、E2E は 8 件すべて通った（`dist` はファイル名が入れ替わる）。道具の版は変えずに作れた
- 追跡しているパスの最長は 64 文字。`public_check.py`（tree・pre-push）は当たりなし
- 流していないもの: 「4. ぶつかったとき」（衝突が無かった）、`AGENTS.md` の全部の試験と `core/audit`、
  更新した版での画面の見た目の確認

## 当て直しを通した記録（2026-12-31）

使い捨ての複製（`git clone --no-local`）で流し、複製ごと捨てた（このリポにはコミットしていない）。

- 上流の `origin/main`（`9259ebe624c7b0e8fa4b4468e4043ad661456925`・切り出し `5adbbc78b380018c05eb6e2f86b802f272cf5075`）を
  `git subtree merge` で取り込んだ。衝突は無かった
- 手順 5 の一覧は上の表の 14 ファイル（どれも `M`）。直しの行は、取り込みの前後で同じだった
- 直しを 1 ファイルずつ外して `FastTests` を流した結果は、5-2 の「試験で気づける範囲」のとおり
- `src/app/app.tsx` の直しを外して `git apply --3way` で当て直すと、衝突なく戻り、`HEAD` との差は無くなった
- `src/locale/en.ts` の直しの 1 か所だけを外すと、`test_only_the_listed_upstream_files_are_changed` は落ちなかった
  （記録の 2 件と、名前の試験が落ちた）
- 流していないもの: 当て直しで衝突が出る場合、`dist/` の作り直しと E2E
