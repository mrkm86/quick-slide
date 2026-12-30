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
ref='@open-slide/core@X.Y.Z'            # 取り込むタグ
git -C "$work/upstream" rev-parse "$ref^{commit}"
git -C "$work/upstream" subtree split --prefix=packages/core -b core-split "$ref"
split=$(git -C "$work/upstream" rev-parse core-split)
```

同じ分割をやり直すと同じ SHA になる（2.6.0 なら `89040a88…`）。前の切り出しが、新しい切り出しの祖先になる
（`git -C "$work/upstream" merge-base --is-ancestor 89040a88d66e035e8a0ed553efddfbb613409615 core-split`）。

### 3. 取り込む

```bash
git fetch --no-tags "$work/upstream" core-split
git subtree merge --prefix=open-slide --squash "$split" \
  -m "open-slide の core を更新する: $ref（コミット <上流のコミット>）"
git show -s --format=%B HEAD^2          # git-subtree-split が $split であること
```

`-m` はマージのコミットにだけ付く。squash のコミットの本文（`git-subtree-split` の行）は直さない。

上流の根の `LICENSE` は切り出しに含まれないので、変わっていないかを見て、変わっていれば写し直す
（`THIRD-PARTY-NOTICES.md` の版と著作権表示も直す）。

```bash
git -C "$work/upstream" show "$ref:LICENSE" | diff - open-slide/LICENSE
```

第三者由来の部品（`open-slide/src` の shadcn/ui・svgl。`THIRD-PARTY-NOTICES.md`）が増えていないかも見て、
増えていれば表示を足す。

### 4. ぶつかったとき

このリポで `open-slide/` の中を直していて、上流も同じ所を変えていると、ふつうのマージの衝突になる。
ファイルを直して `git add` し、`git commit` する。こちらの直しの意図を残し、上流の新しい形に合わせる。
`dist/` の衝突は直さない。どちらかを選んで進め、次の作り直しで置き換える。やめるときは `git merge --abort`。

### 5. dist を作り直す

```bash
python3 tools/open_slide_dist.py update   # 作り直して、dist と控え（tools/open_slide_dist.json）を書き換える
QUICK_SLIDE_OPEN_SLIDE_E2E=1 bash tests/run.sh -k open_slide_dist
```

上流の `pnpm-lock.yaml` で `tsdown`・`rolldown`・`typescript` の版が変わっていたら、先に
`tools/open_slide_dist.py` の `TOOLS` を合わせる。作り直した `dist` と控えは、まとめてコミットする。

### 6. 切り出した物との差を確かめる

このリポで足したのは `LICENSE` と `dist/` だけ（中身を直していないあいだ）。次の出力が `A LICENSE` と
`A dist/…` だけなら、上流と一致している。

```bash
git diff-tree -r --name-status "$split^{tree}" HEAD:open-slide
```

2.6.0 の切り出した木は `89a5e1aef2304059f08a1c9e02296b5e4b0fc73d`。取り込んだ直後は
`git rev-parse HEAD:open-slide` がこの値になる。この木は squash コミットの木なので、どの clone にもあり、
上流を取り直さずに `git diff-tree -r --name-status 89a5e1aef2304059f08a1c9e02296b5e4b0fc73d HEAD:open-slide` で確かめられる。

上流の履歴が入っていないことは、取り込みのマージの 2 番目の親（squash コミット）で見る。
親が無い 1 コミット（更新のあとは、取り込みの回数と同じ数）になる。

```bash
git log --oneline <取り込みのマージのコミット>^2
```

### 7. 全体を確かめる

`AGENTS.md` の「テスト」と `python3 core/audit/audit.py`。push の前の `public_check` が上流の行に当たったら、
例外を足す前に人に確かめる。追跡しているパスの長さは次で見る（200 文字以内）。

```bash
git ls-files open-slide | awk '{print length($0)}' | sort -rn | head -1
```

## 実際に通した記録（2026-12-30）

使い捨ての複製（`git clone --no-local`）で通し、取り込みはコミットしていない（複製ごと捨てた）。

- 2.6.0 より新しいタグは無かったので、上流の main（`9259ebe624c7b0e8fa4b4468e4043ad661456925`、
  `packages/core` は 13 コミット先、版の表記は 2.6.0 のまま）を取り込んだ。
  切り出しは `5adbbc78b380018c05eb6e2f86b802f272cf5075`
- このブランチを merge commit で main に入れた形にしてから `git subtree merge` した。前の取り込みを起点に認識し
  （`changes from 89040a8..5adbbc7`）、**衝突は無かった**（こちらは上流の中身を直していないため）
- 取り込んだ直後の `check` は「入力が記録と違う」で落ち、`update` のあとは通った。道具の版は変えずに作れた。
  dist はファイルの名前（内容のハッシュ入り）が入れ替わる
- `public_check.py`（tree・pre-push）は当たりなし
- `git remote set-url --push upstream DISABLED` のあと、push は失敗した
- 別の使い捨ての複製で `gh repo set-default` と `--view` を流し、既定が `mrkm86/quick-slide` になった
- この更新版では `open-slide dev` の起動は確かめていない
