# 医療機関検索（iryo-search.html）のデータ更新手順

医療情報ネットのオープンデータは年2回（6月1日時点・12月1日時点）ほど更新されます。
新しい版が出たら、次の手順で `data/iryo.json` と `iryo-search.html` の中のデータを作り直します。

## 1. データをダウンロードする

作業用フォルダ（リポジトリの外。例：デスクトップの `iryo_work`）に保存します。CSVは大きい（合計300MB程度）のでリポジトリには入れません。

### 医療情報ネット（診療科・診療時間・休診日）
- ページ：https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryou/newpage_43373.html
- いちばん新しい時点の、次の6つのZIPをダウンロードして展開する
  - 01-1 病院 施設票 ／ 01-2 病院 診療科・診療時間票
  - 02-1 診療所 施設票 ／ 02-2 診療所 診療科・診療時間票
  - 03-1 歯科診療所 施設票 ／ 03-2 歯科診療所 診療科・診療時間票
- 展開したCSV（例：`01-1_hospital_facility_info_20260601.csv`）を1つのフォルダ（例：`iryo_work\mhlw`）にまとめる
- 「○年○月時点」は、ファイル名の日付（`_20260601`）から自動で入ります

### 九州厚生局（電話番号）
- ページ：https://kouseikyoku.mhlw.go.jp/kyushu/gyomu/gyomu/hoken_kikan/index_00006.html
  （「コード内容別医療機関一覧表（指定一覧）」）
- いちばん新しい月の **宮崎県** の「エクセルデータ（ZIP）」をダウンロードする（展開しなくてよい）

## 2. スクリプトを動かす

リポジトリのフォルダで：

```
python scripts/build_iryo.py --mhlw "<CSVのフォルダ>" --kyushu "<宮崎県のZIP>"
```

例：
```
python scripts/build_iryo.py --mhlw "C:\Users\Owner\Desktop\iryo_work\mhlw" --kyushu "C:\Users\Owner\Desktop\iryo_work\r8_11_miyazaki.zip"
```

終わると、件数・電話番号が見つかった数・診療科の一覧が表示されます。

## 3. 結果を確認する

- `scripts/iryo_tel_unmatched.txt` … 電話番号を突き合わせできなかった施設の一覧。
  下のほうに「自動で突き合わせた施設」の対応表もあるので、名前がずれていないかざっと見る。
- 突き合わせできなかった施設の電話番号がわかったら、`scripts/iryo_tel_override.csv` に
  `ID,電話,メモ` の形で1行ずつ書いて、もう一度スクリプトを動かす（IDは unmatched.txt の左端の番号）。
- 検索結果に出したくない施設（特養・老健の中の入所者向け診療所など）は、`scripts/iryo_exclude.csv` に
  `ID,名前,理由` の形で書く。次回以降の更新でも自動で外れる。
  スクリプトが「除外リストにあるが今回のデータに無いID」と表示したら、閉院などで消えた施設なので、その行は消してよい。
- 新しく加わった施設の中に「特別養護老人ホーム○○診療所」のような施設内の診療所がないか、件数表示と一緒にざっと確認する。
- 診療科の一覧に、新しい名前（例：「脳神経内科」「総合診療科」）が出ていたら、
  `iryo-search.html` の `DEPTS`（診療科ボタンの定義）に追加する。
- ブラウザで `iryo-search.html` を開いて、表示・件数・ページ下の「○年○月時点」を確認する。

## 4. 公開する

`data/iryo.json`・`iryo-search.html`（と変更した場合は `scripts/iryo_tel_override.csv`）をコミットして push。
