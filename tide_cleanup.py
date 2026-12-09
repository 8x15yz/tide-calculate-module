#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tide_cleanup.py

특정 날짜의 EOT20 tide 데이터를 S3 + MongoDB에서 삭제.

Usage:
  # 확인만 (실제 삭제 안 함)
  python tide_cleanup.py --date 20260501 --dry-run

  # 실제 삭제
  python tide_cleanup.py --date 20260501
"""

import argparse
import os
from datetime import datetime, timezone, date
from pathlib import Path
from typing import Optional

import boto3
from pymongo import MongoClient

UTC = timezone.utc

# S3
DST_BUCKET = os.getenv("S3_BUCKET", "optimal-loads")
DST_REGION = os.getenv("AWS_REGION", "ap-northeast-2")

# MongoDB
MONGO_URI    = os.getenv("MONGO_URI", "")
MONGO_DB     = os.getenv("MONGO_DB", "optimal_loads")
MONGO_COL    = os.getenv("MONGO_COL", "assets_metadata")
DIR_COL_NAME = os.getenv("MONGO_DIR_COL", "directories")

SOURCE   = "eot20"
MODEL    = "tide"
VARIABLE = "tidal_elevation"


def parse_date_arg(s: str) -> date:
    s = s.strip()
    if len(s) == 8 and s.isdigit():
        return datetime.strptime(s, "%Y%m%d").date()
    return datetime.fromisoformat(s).date()


def run_cleanup(target_date: date, dry_run: bool) -> None:
    tag = "DRY-RUN" if dry_run else "LIVE"
    print(f"\n{'='*60}")
    print(f"  EOT20 Tide Cleanup  [{tag}]")
    print(f"{'='*60}")
    print(f"  대상 날짜 : {target_date}")
    print(f"  S3 버킷   : {DST_BUCKET}")
    print(f"  MongoDB   : {MONGO_DB}.{MONGO_COL}")
    print()

    # -----------------------------------------------
    # 1. S3 삭제
    # -----------------------------------------------
    s3_prefix = (
        f"{SOURCE}/{MODEL}"
        f"/{target_date:%Y}/{target_date:%Y-%m}/{target_date:%Y-%m-%d}/"
    )

    print(f"[S3] prefix: s3://{DST_BUCKET}/{s3_prefix}")

    try:
        s3 = boto3.client("s3", region_name=DST_REGION)
        resp = s3.list_objects_v2(Bucket=DST_BUCKET, Prefix=s3_prefix)
        objects = resp.get("Contents", [])

        if not objects:
            print(f"[S3] 삭제할 파일 없음")
        else:
            print(f"[S3] 발견된 파일 {len(objects)}개:")
            for obj in objects:
                print(f"       {obj['Key']}  ({obj['Size']:,} bytes)")

            if not dry_run:
                delete_keys = [{"Key": obj["Key"]} for obj in objects]
                s3.delete_objects(
                    Bucket=DST_BUCKET,
                    Delete={"Objects": delete_keys},
                )
                print(f"[S3] ✅ {len(objects)}개 삭제 완료")
            else:
                print(f"[S3] DRY-RUN → 실제 삭제 안 함")

    except Exception as e:
        print(f"[S3] ❌ {e}")

    print()

    # -----------------------------------------------
    # 2. MongoDB assets_metadata 삭제
    # -----------------------------------------------
    if not MONGO_URI:
        print("[Mongo] MONGO_URI 없음 → 스킵")
        return

    mongo  = MongoClient(MONGO_URI)
    col    = mongo[MONGO_DB][MONGO_COL]
    dir_col = mongo[MONGO_DB][DIR_COL_NAME]

    # valid_time_utc 기준으로 당일 8개 삭제
    date_str = target_date.strftime("%Y-%m-%d")
    query = {
        "source": SOURCE,
        "model":  MODEL,
        "variable": VARIABLE,
        "valid_time_utc": {"$regex": f"^{date_str}"},
    }

    docs = list(col.find(query, {"natural_key": 1, "valid_time_utc": 1, "_id": 0}))
    print(f"[Mongo assets] 발견된 문서 {len(docs)}개:")
    for d in docs:
        print(f"       {d.get('valid_time_utc')}  ({d.get('natural_key', '')[:60]}...)")

    if not dry_run:
        result = col.delete_many(query)
        print(f"[Mongo assets] ✅ {result.deleted_count}개 삭제 완료")
    else:
        print(f"[Mongo assets] DRY-RUN → 실제 삭제 안 함")

    print()

    # -----------------------------------------------
    # 3. MongoDB directories 삭제
    # -----------------------------------------------
    # 당일 날짜 디렉토리와 그 하위만 삭제
    # 상위(연/월) 디렉토리는 다른 날짜 데이터가 있을 수 있으므로 건드리지 않음
    dir_target = (
        f"{SOURCE}/{MODEL}"
        f"/{target_date:%Y}/{target_date:%Y-%m}/{target_date:%Y-%m-%d}/"
    )
    dir_query = {"_id": {"$regex": f"^{dir_target}"}}

    dir_docs = list(dir_col.find(dir_query, {"_id": 1}))
    print(f"[Mongo directories] 발견된 디렉토리 {len(dir_docs)}개:")
    for d in dir_docs:
        print(f"       {d['_id']}")

    if not dry_run:
        result = dir_col.delete_many(dir_query)
        print(f"[Mongo directories] ✅ {result.deleted_count}개 삭제 완료")

        # 부모 디렉토리(월별)의 children_dirs에서 당일 항목 제거
        parent_dir = f"{SOURCE}/{MODEL}/{target_date:%Y}/{target_date:%Y-%m}/"
        child_name = f"{target_date:%Y-%m-%d}/"
        dir_col.update_one(
            {"_id": parent_dir},
            {"$pull": {"children_dirs": child_name}},
        )
        print(f"[Mongo directories] ✅ 부모 디렉토리 children 정리 완료")
    else:
        print(f"[Mongo directories] DRY-RUN → 실제 삭제 안 함")

    print(f"\n{'='*60}")
    print(f"  완료  [{tag}]  대상: {target_date}")
    print(f"{'='*60}\n")


def main() -> None:
    p = argparse.ArgumentParser(
        description="EOT20 tide 데이터 S3 + MongoDB 삭제"
    )
    p.add_argument("--date",    required=True, help="삭제 대상 날짜 YYYYMMDD")
    p.add_argument("--dry-run", action="store_true", help="실제 삭제 없이 확인만")
    args = p.parse_args()

    target_date = parse_date_arg(args.date)
    run_cleanup(target_date=target_date, dry_run=args.dry_run)


if __name__ == "__main__":
    main()