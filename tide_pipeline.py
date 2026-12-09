#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tide_pipeline.py

EOT20 기반 전지구 천문조 조위 데이터 생성 + S3 업로드 + MongoDB 메타데이터 적재.
기존 noaa_pipeline.py / assets_metadata / directories 컬렉션 구조와 동일하게 맞춤.

Usage:
  # 테스트 (오늘 하루, 로컬만)
  python tide_pipeline.py --start-date 20260520 --end-date 20260520 --no-s3 --no-mongo

  # 전체 생성 + S3 + Mongo
  python tide_pipeline.py --start-date 20260101 --end-date 20261231

  # S3만, Mongo 없이
  python tide_pipeline.py --start-date 20260101 --end-date 20261231 --no-mongo

환경변수:
  S3_BUCKET      목적지 S3 버킷명  (기본: optimal-loads)
  AWS_REGION     S3 리전           (기본: ap-northeast-2)
  MONGO_URI      MongoDB 연결 URI  (없으면 Mongo 비활성화)
  MONGO_DB       DB명              (기본: optimal_loads)
  MONGO_COL      컬렉션명          (기본: assets_metadata)
  MONGO_DIR_COL  디렉토리 컬렉션   (기본: directories)
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import boto3
import numpy as np
import xarray as xr
from pymongo import ASCENDING, MongoClient

# generate_eot20_tide.py 가 같은 디렉토리에 있어야 함
sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate_eot20_tide import (
    ALL_CONSTITUENTS,
    GridSpec,
    load_all_constituents,
    predict_tide_field,
    write_netcdf,
)


# =============================================================================
# 설정
# =============================================================================

SOURCE       = "eot20"
MODEL        = "tide"
DATASET_CODE = "computed"
ASSET_TYPE   = "forecast"
STREAM       = "ocean"
VARIABLE     = "tidal_elevation"
NAME_EN      = "Astronomical Tide Height"
UNIT         = "m"
STEP_HOURS   = 3
PHASE_SIGN   = -1

UTC = timezone.utc

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_ROOT  = SCRIPT_DIR / "out_eot20_tide" / "netcdf"
OCEAN_DIR  = SCRIPT_DIR / "ocean_tides" / "ocean_tides"

DST_BUCKET = os.getenv("S3_BUCKET", "optimal-loads")
DST_REGION = os.getenv("AWS_REGION", "ap-northeast-2")
S3_PREFIX  = f"{SOURCE}/{MODEL}"

MONGO_URI    = os.getenv("MONGO_URI", "")
MONGO_DB     = os.getenv("MONGO_DB", "optimal_loads")
MONGO_COL    = os.getenv("MONGO_COL", "assets_metadata")
DIR_COL_NAME = os.getenv("MONGO_DIR_COL", "directories")

ROOT_DIR = f"{SOURCE}/{MODEL}/"

DELETE_LOCAL_AFTER_UPLOAD = True


# =============================================================================
# MongoDB 초기화
# =============================================================================

mongo: Optional[MongoClient] = None
col     = None
dir_col = None

def init_mongo() -> None:
    global mongo, col, dir_col
    if not MONGO_URI:
        print("⚠️  MONGO_URI 없음 → Mongo 비활성화")
        return
    mongo   = MongoClient(MONGO_URI)
    col     = mongo[MONGO_DB][MONGO_COL]
    dir_col = mongo[MONGO_DB][DIR_COL_NAME]
    try:
        col.create_index([("natural_key", ASCENDING)], unique=True)
        col.create_index([("valid_time_utc", ASCENDING)])
        col.create_index([("run_time_utc",   ASCENDING)])
        col.create_index([("valid_key",      ASCENDING)])
        col.create_index([("inventory_directory", ASCENDING), ("name", ASCENDING)])
        dir_col.create_index([("parent", ASCENDING), ("name", ASCENDING)])
        dir_col.create_index([("last_modified", ASCENDING)])
    except Exception:
        pass
    print(f"✅  MongoDB 연결: {MONGO_DB}.{MONGO_COL}")


# =============================================================================
# 공통 유틸
# =============================================================================

def iso_z(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

def utc_now() -> datetime:
    return datetime.now(UTC)

def parse_date_arg(s: str) -> date:
    s = s.strip()
    if len(s) == 8 and s.isdigit():
        return datetime.strptime(s, "%Y%m%d").date()
    return datetime.fromisoformat(s).date()


# =============================================================================
# S3
# =============================================================================

def build_s3_key(valid_time: datetime, filename: str) -> str:
    return (
        f"{S3_PREFIX}"
        f"/{valid_time:%Y}"
        f"/{valid_time:%Y-%m}"
        f"/{valid_time:%Y-%m-%d}"
        f"/{filename}"
    )

def upload_to_s3(s3_client, local_path: Path, s3_key: str) -> None:
    s3_client.upload_file(
        str(local_path),
        DST_BUCKET,
        s3_key,
        ExtraArgs={"ContentType": "application/x-netcdf"},
    )


# =============================================================================
# MongoDB — directories
# =============================================================================

def _norm_dir(d: str) -> str:
    d = (d or "").strip().lstrip("/")
    if d and not d.endswith("/"):
        d += "/"
    return d

def _split_dir(d: str) -> Tuple[Optional[str], str]:
    d = _norm_dir(d)
    if not d:
        return None, ""
    parts = [p for p in d.strip("/").split("/") if p]
    if not parts:
        return None, ""
    name = parts[-1]
    if len(parts) == 1:
        return None, name
    parent = "/".join(parts[:-1]) + "/"
    return parent, name

def upsert_directories_from_doc(doc: Dict[str, Any]) -> None:
    if dir_col is None:
        return
    inv_dir = _norm_dir(doc.get("inventory_directory", ""))
    if not inv_dir or not inv_dir.startswith(ROOT_DIR):
        return

    lm  = doc.get("created_at", utc_now())
    now = utc_now()
    cur = inv_dir

    while cur and cur.startswith(ROOT_DIR):
        parent, name = _split_dir(cur)
        dir_col.update_one(
            {"_id": cur},
            {
                "$setOnInsert": {
                    "dir": cur, "parent": parent, "name": name,
                    "children_dirs": [], "created_at": now,
                },
                "$max": {"last_modified": lm},
                "$set": {"updated_at": now},
            },
            upsert=True,
        )
        if parent and parent.startswith(ROOT_DIR):
            p_parent, p_name = _split_dir(parent)
            dir_col.update_one(
                {"_id": parent},
                {
                    "$setOnInsert": {
                        "dir": parent, "parent": p_parent, "name": p_name,
                        "children_dirs": [], "created_at": now,
                    },
                    "$max": {"last_modified": lm},
                    "$set": {"updated_at": now},
                },
                upsert=True,
            )
            dir_col.update_one(
                {"_id": parent},
                {
                    "$addToSet": {"children_dirs": name + "/"},
                    "$max": {"last_modified": lm},
                    "$set": {"updated_at": now},
                },
            )
        cur = parent

    # ROOT_DIR("eot20/tide/")의 상위인 source 디렉토리("eot20/")는
    # startswith 조건에 걸려 while 루프에서 생성되지 않으므로 명시적으로 upsert
    source_dir = SOURCE + "/"          # "eot20/"
    top_child  = MODEL + "/"           # "tide/"
    if source_dir != ROOT_DIR:
        dir_col.update_one(
            {"_id": source_dir},
            {
                "$setOnInsert": {
                    "dir": source_dir, "parent": None, "name": SOURCE,
                    "created_at": now,
                },
                "$max": {"last_modified": lm},
                "$set": {"updated_at": now},
                "$addToSet": {"children_dirs": top_child},
            },
            upsert=True,
        )


# =============================================================================
# MongoDB — assets_metadata doc 빌더
# =============================================================================

def build_asset_doc(
    *,
    valid_time: datetime,
    filename: str,
    local_path: Path,
    s3_key: Optional[str],
) -> Dict[str, Any]:

    size_bytes = local_path.stat().st_size

    natural_key = (
        f"{DATASET_CODE}|{SOURCE}|{MODEL}|{ASSET_TYPE}|{STREAM}|{VARIABLE}"
        f"|valid={iso_z(valid_time)}"
    )
    valid_key = natural_key

    inv_dir = (
        f"{SOURCE}/{MODEL}"
        f"/{valid_time:%Y}/{valid_time:%Y-%m}/{valid_time:%Y-%m-%d}/"
    )

    doc: Dict[str, Any] = {
        "source":       SOURCE,
        "dataset_code": DATASET_CODE,
        "variable":     VARIABLE,
        "name_en":      NAME_EN,
        "unit":         UNIT,
        "model":        MODEL,
        "type":         ASSET_TYPE,
        "stream":       STREAM,
        "resolution":   {"lon_deg": 0.25, "lat_deg": 0.25},

        "run_time_utc":   iso_z(valid_time),
        "step_hours":     0,
        "valid_time_utc": iso_z(valid_time),

        "year":  int(valid_time.strftime("%Y")),
        "month": int(valid_time.strftime("%m")),

        "name":         filename,
        "format":       "netcdf",
        "content_type": "application/x-netcdf",
        "size_bytes":   size_bytes,

        "created_at": utc_now(),

        "natural_key": natural_key,
        "valid_key":   valid_key,

        "source_parameters": {
            "eot20": {
                "model":        "EOT20",
                "version":      "1.0.0",
                "constituents": len(ALL_CONSTITUENTS),
                "epoch":        "1900-01-01T00:00:00Z",
                "phase_sign":   PHASE_SIGN,
                "note": (
                    "Astronomical tide only. "
                    "Does not include storm surge, wave height, "
                    "or meteorological water level."
                ),
            }
        },

        "inventory_directory": inv_dir,
        "inventory_name": f"{DATASET_CODE}_{VARIABLE}_{valid_time:%Y%m%d_%H}Z",
    }

    if s3_key:
        doc["s3"] = {"bucket": DST_BUCKET, "region": DST_REGION, "key": s3_key}

    return doc


def upsert_mongo(doc: Dict[str, Any]) -> None:
    if col is None:
        return
    nk = doc["natural_key"]
    col.update_one({"natural_key": nk}, {"$setOnInsert": doc}, upsert=True)
    upsert_directories_from_doc(doc)


# =============================================================================
# 메인 파이프라인
# =============================================================================

def run_pipeline(start: date, end: date, no_s3: bool, no_mongo: bool) -> None:
    grid = GridSpec(dx=0.25, dy=0.25)

    # run_time = 스크립트 실행일 당일 00Z (전체 공통)
    today = date.today()
    run_time = datetime(today.year, today.month, today.day, 0, 0, 0, tzinfo=UTC)

    total_files = (end - start).days + 1
    total_files *= (24 // STEP_HOURS)

    print(f"\n{'='*60}")
    print(f"  EOT20 Tide Pipeline")
    print(f"{'='*60}")
    print(f"  날짜 범위   : {start} ~ {end}  ({(end - start).days + 1}일)")
    print(f"  파일 수     : {total_files}개  ({STEP_HOURS}h 간격)")
    print(f"  run_time    : {iso_z(run_time)}  (실행일 기준)")
    print(f"  ocean_dir   : {OCEAN_DIR}")
    print(f"  S3          : {'OFF' if no_s3 else f's3://{DST_BUCKET}/{S3_PREFIX}/...'}")
    print(f"  MongoDB     : {'OFF' if no_mongo else ('ON' if col is not None else 'OFF (MONGO_URI 없음)')}")
    print()

    if not OCEAN_DIR.exists():
        raise SystemExit(f"❌ ocean_dir 없음: {OCEAN_DIR}")

    s3_client = None
    if not no_s3:
        s3_client = boto3.client("s3", region_name=DST_REGION)

    # 분조 파일 1회 로드
    print(f"[LOAD] EOT20 분조 파일 로드 중 ({len(ALL_CONSTITUENTS)}개) ...")
    constituent_data = load_all_constituents(OCEAN_DIR, ALL_CONSTITUENTS, grid)
    print(f"[LOAD] 완료: {len(constituent_data)}개 분조\n")

    done = 0
    ok   = 0
    current = start

    while current <= end:
        for hour in range(0, 24, STEP_HOURS):
            valid_time = datetime(
                current.year, current.month, current.day,
                hour, 0, 0, tzinfo=UTC,
            )
            tag      = valid_time.strftime("%Y%m%d_%HZ")
            filename = f"tidal_elevation_{tag}.nc"

            local_dir = (
                DATA_ROOT
                / valid_time.strftime("%Y")
                / valid_time.strftime("%Y%m%d")
            )
            local_path = local_dir / filename
            local_dir.mkdir(parents=True, exist_ok=True)

            done += 1
            print(f"[{done:04d}/{total_files}] {tag}", end="  ", flush=True)

            try:
                # 1) 계산
                tide = predict_tide_field(constituent_data, valid_time, grid, PHASE_SIGN)

                # 2) NetCDF 저장
                write_netcdf(tide, local_path, valid_time, list(constituent_data.keys()))
                print("NC ✅", end="  ", flush=True)

                # 3) S3 업로드
                s3_key = None
                if s3_client is not None:
                    s3_key = build_s3_key(valid_time, filename)
                    upload_to_s3(s3_client, local_path, s3_key)
                    print("S3 ✅", end="  ", flush=True)

                # 4) MongoDB
                if not no_mongo and col is not None:
                    doc = build_asset_doc(
                        valid_time=valid_time,
                        filename=filename,
                        local_path=local_path,
                        s3_key=s3_key,
                    )
                    upsert_mongo(doc)
                    print("Mongo ✅", end="  ", flush=True)

                # 5) 로컬 삭제 (S3 성공 시)
                if DELETE_LOCAL_AFTER_UPLOAD and s3_key and local_path.exists():
                    local_path.unlink()

                print()
                ok += 1

            except Exception as e:
                print(f"❌ {e}")

        current += timedelta(days=1)

    print(f"\n{'='*60}")
    print(f"  완료: {ok}/{done}  성공")
    print(f"{'='*60}\n")


# =============================================================================
# CLI
# =============================================================================

def main() -> None:
    global OCEAN_DIR

    p = argparse.ArgumentParser(
        description="EOT20 tide 데이터 생성 + S3 업로드 + MongoDB 메타데이터 적재"
    )
    p.add_argument("--start-date",  required=True, help="시작일 YYYYMMDD")
    p.add_argument("--end-date",    required=True, help="종료일 YYYYMMDD (inclusive)")
    p.add_argument("--no-s3",       action="store_true", help="S3 업로드 비활성화")
    p.add_argument("--no-mongo",    action="store_true", help="MongoDB 적재 비활성화")
    p.add_argument("--ocean-dir",   default=None,
                   help="EOT20 분조 파일 디렉토리 (기본: ocean_tides/ocean_tides)")
    args = p.parse_args()

    if args.ocean_dir:
        OCEAN_DIR = Path(args.ocean_dir)

    if not args.no_mongo:
        init_mongo()

    start = parse_date_arg(args.start_date)
    end   = parse_date_arg(args.end_date)

    if start > end:
        raise SystemExit("❌ start-date가 end-date보다 늦습니다.")

    run_pipeline(start=start, end=end, no_s3=args.no_s3, no_mongo=args.no_mongo)


if __name__ == "__main__":
    main()