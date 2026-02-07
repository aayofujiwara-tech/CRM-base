#!/usr/bin/env python3
"""
CRMマスターテンプレートへの高精度データ流し込みプログラム

複数の異なる形式のリスト（病院、紹介会社、包括センター）を、
CRMマスターテンプレートへ正確に変換・統合する。
"""

import csv
import glob
import os
import re
import shutil
import sys
import unicodedata
from datetime import datetime


# === 定数定義 ===

TEMPLATE_COLUMNS = [
    "顧客名", "種別", "詳細種別", "エリア", "住所",
    "電話番号", "FAX番号", "窓口/キーマン", "特徴/強み",
    "ステータス", "最終接触日", "見込みランク",
    "併設サービス利用見込み", "備考",
]

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
OUTPUT_FILE = os.path.join(BASE_DIR, "CRM_Final_Master.csv")
PROCESSED_DIR = os.path.join(BASE_DIR, "processed")


# === ユーティリティ関数 ===

def zen_to_han(text: str) -> str:
    """全角英数字・記号を半角に変換する。"""
    if not text:
        return text
    return unicodedata.normalize("NFKC", text)


def normalize_phone(text: str) -> str:
    """電話番号を正規化する。全角→半角変換し、ハイフン形式を統一する。"""
    if not text:
        return ""
    text = zen_to_han(text.strip())
    # 各種ハイフン・ダッシュ・マイナス記号を半角ハイフンに統一
    text = re.sub(r"[−–—ー－\u2010\u2011\u2012\u2013\u2014\u2015\u2212\uFF0D\u30FC]", "-", text)
    # 数字とハイフンのみ残す（先頭の+は国際番号用に許容）
    text = re.sub(r"[^\d\-+]", "", text)
    # 連続ハイフンを1つに
    text = re.sub(r"-{2,}", "-", text)
    # 先頭・末尾のハイフン除去
    text = text.strip("-")
    return text


def extract_fax_from_text(text: str) -> tuple[str, str]:
    """テキストからFAX番号を抽出し、(FAX番号, FAX除外後テキスト)を返す。"""
    if not text:
        return ("", "")
    text = zen_to_han(text)
    # 各種ハイフン・ダッシュ記号を半角ハイフンに統一（パターンマッチの前処理）
    text = re.sub(r"[−–—ー－\u2010\u2011\u2012\u2013\u2014\u2015\u2212\uFF0D\u30FC]", "-", text)
    # FAX: or FAX： に続く番号を抽出
    fax_pattern = r"FAX\s*[:：]\s*([\d\-]+)"
    match = re.search(fax_pattern, text, re.IGNORECASE)
    fax = ""
    remaining = text
    if match:
        fax = normalize_phone(match.group(1))
        remaining = text[:match.start()] + text[match.end():]
    # 残りテキストの整形
    remaining = remaining.strip()
    remaining = re.sub(r"\s{2,}", " ", remaining)
    return (fax, remaining)


def safe_get(row: dict, key: str) -> str:
    """辞書から安全に値を取得する。キーが存在しない場合は空文字を返す。"""
    val = row.get(key, "")
    if val is None:
        return ""
    return str(val).strip()


def make_empty_record() -> dict:
    """テンプレートカラムに合わせた空レコードを生成する。"""
    return {col: "" for col in TEMPLATE_COLUMNS}


def read_csv_auto(filepath: str) -> list[dict]:
    """CSVファイルを自動エンコーディング検出で読み込む。"""
    for encoding in ["utf-8-sig", "utf-8", "cp932", "shift_jis", "euc-jp"]:
        try:
            with open(filepath, "r", encoding=encoding, newline="") as f:
                reader = csv.DictReader(f)
                rows = list(reader)
                return rows
        except (UnicodeDecodeError, UnicodeError):
            continue
    raise ValueError(f"ファイルのエンコーディングを自動検出できませんでした: {filepath}")


# === ソース別変換関数 ===

def transform_hospital(rows: list[dict]) -> list[dict]:
    """病院リストをCRMテンプレートに変換する。"""
    results = []
    for row in rows:
        rec = make_empty_record()

        rec["顧客名"] = safe_get(row, "病院名")
        rec["種別"] = "病院"
        rec["詳細種別"] = safe_get(row, "病院タイプ")
        rec["エリア"] = safe_get(row, "府県名")
        rec["住所"] = safe_get(row, "住所")
        rec["電話番号"] = normalize_phone(safe_get(row, "電話番号"))

        # 地域連携室・相談窓口からFAXと窓口情報を分離
        liaison_raw = safe_get(row, "地域連携室・相談窓口")
        fax, keyman = extract_fax_from_text(liaison_raw)
        rec["FAX番号"] = fax
        rec["窓口/キーマン"] = keyman

        # 特徴/強み = アプローチ戦略 + 備考
        approach = safe_get(row, "アプローチ戦略")
        note = safe_get(row, "備考")
        parts = [p for p in [approach, note] if p]
        rec["特徴/強み"] = "／".join(parts)

        if rec["顧客名"]:
            results.append(rec)

    return results


def transform_agency(rows: list[dict]) -> list[dict]:
    """紹介会社リストをCRMテンプレートに変換する。"""
    # 除外対象のキーワード
    skip_keywords = ["白いところ"]
    results = []

    for row in rows:
        company = safe_get(row, "会社名")

        # 作業行を除外
        if not company or any(kw in company for kw in skip_keywords):
            continue

        rec = make_empty_record()
        rec["顧客名"] = company
        rec["種別"] = "紹介会社"
        rec["詳細種別"] = safe_get(row, "運営組織名")
        rec["住所"] = safe_get(row, "住所")
        rec["電話番号"] = normalize_phone(safe_get(row, "電話番号"))
        rec["FAX番号"] = normalize_phone(safe_get(row, "FAX番号"))
        rec["窓口/キーマン"] = safe_get(row, "代表者")
        rec["特徴/強み"] = safe_get(row, "特徴・強み")

        results.append(rec)

    return results


def transform_houkatsu(rows: list[dict]) -> list[dict]:
    """包括センターリストをCRMテンプレートに変換する。"""
    results = []

    for row in rows:
        rec = make_empty_record()

        rec["顧客名"] = safe_get(row, "センター名")
        rec["種別"] = "地域包括支援センター"
        rec["詳細種別"] = safe_get(row, "エリア分類")
        rec["住所"] = safe_get(row, "住所")
        rec["電話番号"] = normalize_phone(safe_get(row, "電話番号"))
        rec["FAX番号"] = normalize_phone(safe_get(row, "FAX番号"))
        rec["窓口/キーマン"] = safe_get(row, "運営主体")
        rec["特徴/強み"] = safe_get(row, "想定提案内容")

        if rec["顧客名"]:
            results.append(rec)

    return results


# === 検証関数 ===

def validate_records(records: list[dict]) -> bool:
    """
    二段階認証方式の検証フェーズ。
    全レコードがテンプレート定義と一致しているか確認する。
    """
    errors = []

    for i, rec in enumerate(records):
        # カラム数チェック
        if len(rec) != len(TEMPLATE_COLUMNS):
            errors.append(
                f"  行 {i + 1}: カラム数不一致 (期待: {len(TEMPLATE_COLUMNS)}, 実際: {len(rec)})"
            )

        # カラム名チェック
        rec_keys = list(rec.keys())
        if rec_keys != TEMPLATE_COLUMNS:
            missing = set(TEMPLATE_COLUMNS) - set(rec_keys)
            extra = set(rec_keys) - set(TEMPLATE_COLUMNS)
            if missing:
                errors.append(f"  行 {i + 1}: 不足カラム: {missing}")
            if extra:
                errors.append(f"  行 {i + 1}: 余剰カラム: {extra}")

    if errors:
        print("[検証エラー]")
        for e in errors:
            print(e)
        return False

    print(f"[検証OK] 全 {len(records)} 件のレコードがテンプレートに適合しています。")
    return True


# === 重複排除 ===

def deduplicate(records: list[dict]) -> list[dict]:
    """「顧客名」と「電話番号」の組み合わせで重複チェックし、後から来たレコードを優先する。"""
    seen: dict[tuple[str, str], int] = {}
    result: list[dict] = []
    dup_count = 0

    for rec in records:
        key = (rec.get("顧客名", ""), rec.get("電話番号", ""))
        if key in seen:
            # 後から来たレコード（新規分）を優先 → 上書き
            result[seen[key]] = rec
            dup_count += 1
        else:
            seen[key] = len(result)
            result.append(rec)

    if dup_count > 0:
        print(f"[重複排除] {dup_count} 件の重複レコードを新規データで上書きしました。")
    else:
        print("[重複排除] 重複レコードはありませんでした。")

    return result


# === ファイル検索 ===

def find_source_files(data_dir: str) -> dict[str, list[str]]:
    """dataディレクトリからソース種別ごとにファイルを検索する。"""
    sources = {
        "hospital": [],
        "agency": [],
        "houkatsu": [],
    }

    if not os.path.isdir(data_dir):
        print(f"[警告] データディレクトリが見つかりません: {data_dir}")
        return sources

    for filepath in glob.glob(os.path.join(data_dir, "*.csv")):
        basename = os.path.basename(filepath)
        if "病院" in basename:
            sources["hospital"].append(filepath)
        elif "紹介会社" in basename:
            sources["agency"].append(filepath)
        elif "包括" in basename:
            sources["houkatsu"].append(filepath)

    return sources


# === 既存マスター読み込み ===

def load_existing_master(filepath: str) -> list[dict]:
    """既存のCRM_Final_Master.csvを読み込んでベースデータとして返す。"""
    if not os.path.isfile(filepath):
        return []
    print(f"[ベース読込] 既存マスター: {os.path.basename(filepath)}")
    rows = read_csv_auto(filepath)
    # テンプレートカラムに合わせて正規化
    result = []
    for row in rows:
        rec = make_empty_record()
        for col in TEMPLATE_COLUMNS:
            rec[col] = safe_get(row, col)
        result.append(rec)
    print(f"  既存レコード数: {len(result)} 件")
    return result


# === アーカイブ機能 ===

def archive_processed_files(file_paths: list[str]) -> None:
    """処理済みファイルをprocessed/ディレクトリへタイムスタンプ付きで移動する。"""
    if not file_paths:
        return
    os.makedirs(PROCESSED_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    print()
    for fpath in file_paths:
        basename = os.path.basename(fpath)
        new_name = f"{timestamp}_{basename}"
        dest = os.path.join(PROCESSED_DIR, new_name)
        shutil.move(fpath, dest)
        print(f"[アーカイブ] {basename} → processed/{new_name}")


# === メイン処理 ===

def main():
    print("=" * 60)
    print("CRM マスターテンプレート データ統合ツール")
    print("=" * 60)
    print()

    # --- A. 実行可否の判定（スキップ機能） ---
    if not os.path.isdir(DATA_DIR):
        print("新規データなし。処理を終了します。")
        print(f"  （データディレクトリが存在しません: {DATA_DIR}）")
        return

    csv_files_in_data = glob.glob(os.path.join(DATA_DIR, "*.csv"))
    if not csv_files_in_data:
        print("新規データなし。処理を終了します。")
        print(f"  （{DATA_DIR} 内にCSVファイルがありません）")
        return

    # ソースファイル検索
    sources = find_source_files(DATA_DIR)
    processed_files: list[str] = []

    new_records: list[dict] = []
    report: dict[str, int] = {}

    # 病院リスト処理
    for fpath in sources["hospital"]:
        fname = os.path.basename(fpath)
        print(f"[読込] 病院リスト: {fname}")
        rows = read_csv_auto(fpath)
        transformed = transform_hospital(rows)
        report[f"病院({fname})"] = len(transformed)
        new_records.extend(transformed)
        processed_files.append(fpath)

    # 紹介会社リスト処理
    for fpath in sources["agency"]:
        fname = os.path.basename(fpath)
        print(f"[読込] 紹介会社リスト: {fname}")
        rows = read_csv_auto(fpath)
        transformed = transform_agency(rows)
        report[f"紹介会社({fname})"] = len(transformed)
        new_records.extend(transformed)
        processed_files.append(fpath)

    # 包括センターリスト処理
    for fpath in sources["houkatsu"]:
        fname = os.path.basename(fpath)
        print(f"[読込] 包括センターリスト: {fname}")
        rows = read_csv_auto(fpath)
        transformed = transform_houkatsu(rows)
        report[f"包括センター({fname})"] = len(transformed)
        new_records.extend(transformed)
        processed_files.append(fpath)

    if not new_records:
        print("\n新規データなし。処理を終了します。")
        print("  （CSVファイルはありますが、対象種別のデータが含まれていません）")
        return

    print()

    # --- B. 差分更新（マージ機能） ---
    base_records = load_existing_master(OUTPUT_FILE)
    base_count = len(base_records)

    # ベース（既存） + 新規 の順で結合 → 重複時は新規（後）が優先される
    merged = base_records + new_records

    print()
    merged = deduplicate(merged)
    print()

    # 検証フェーズ
    if not validate_records(merged):
        print("\n[エラー] 検証に失敗しました。出力を中止します。")
        sys.exit(1)
    print()

    # CSV出力（UTF-8 BOM付き）
    with open(OUTPUT_FILE, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=TEMPLATE_COLUMNS, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        writer.writerows(merged)

    print(f"[出力完了] {OUTPUT_FILE}")
    print(f"  合計レコード数: {len(merged)} 件")

    # --- C. 処理済みファイルの移動（アーカイブ機能） ---
    archive_processed_files(processed_files)

    print()

    # データ整合性レポート
    print("=" * 60)
    print("データ整合性レポート")
    print("=" * 60)
    print(f"{'項目':<50} {'件数':>6}")
    print("-" * 60)
    if base_count > 0:
        print(f"  {'既存マスターレコード':<48} {base_count:>6} 件")
        print("-" * 60)
    total_new = 0
    for source_name, count in report.items():
        print(f"  {source_name:<48} {count:>6} 件")
        total_new += count
    print("-" * 60)
    print(f"  {'新規抽出合計':<48} {total_new:>6} 件")
    print(f"  {'統合・重複排除後':<48} {len(merged):>6} 件")
    print(f"  {'テンプレートカラム数':<48} {len(TEMPLATE_COLUMNS):>6} 列")
    print(f"  {'アーカイブ済みファイル数':<48} {len(processed_files):>6} 件")
    print("=" * 60)


if __name__ == "__main__":
    main()
