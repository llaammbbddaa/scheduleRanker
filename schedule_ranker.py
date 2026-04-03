#!/usr/bin/env python3
"""Rank class schedules by free days and time-of-day concentration."""

from __future__ import annotations

import argparse
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

DAY_ORDER = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
WEEKDAYS = DAY_ORDER[:5]
SCHEDULE_HEADER_RE = re.compile(r"(?m)^Schedule #(\d+)\s*$")
DAY_LINE_RE = re.compile(r"^\s*(Mo|Tu|We|Th|Fr|Sa|Su):\s*(.*)$")
TIME_RANGE_RE = re.compile(r"(\d{1,2}:\d{2}[AP]M)-(\d{1,2}:\d{2}[AP]M)\s*$")


@dataclass
class Meeting:
    day: str
    label: str
    start_min: int
    end_min: int

    @property
    def duration_min(self) -> int:
        if self.end_min >= self.start_min:
            return self.end_min - self.start_min
        return (24 * 60 - self.start_min) + self.end_min

    @property
    def midpoint_min(self) -> float:
        return self.start_min + self.duration_min / 2.0


@dataclass
class ScheduleResult:
    schedule_id: int
    free_days: int
    free_ratio: float
    time_score: float
    edge_share: float
    concentration_index: float
    overall_score: float


def parse_time_to_minutes(token: str) -> int:
    token = token.strip().upper()
    match = re.fullmatch(r"(\d{1,2}):(\d{2})(AM|PM)", token)
    if not match:
        raise ValueError(f"Invalid time format: {token}")

    hour = int(match.group(1))
    minute = int(match.group(2))
    am_pm = match.group(3)

    if hour == 12:
        hour = 0
    if am_pm == "PM":
        hour += 12

    return hour * 60 + minute


def split_schedule_blocks(raw_text: str) -> Iterable[Tuple[int, str]]:
    matches = list(SCHEDULE_HEADER_RE.finditer(raw_text))
    for idx, match in enumerate(matches):
        start = match.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw_text)
        schedule_id = int(match.group(1))
        yield schedule_id, raw_text[start:end]


def parse_meetings(block: str) -> List[Meeting]:
    if "Weekly Grid:" not in block:
        return []

    grid_text = block.split("Weekly Grid:", 1)[1]
    meetings: List[Meeting] = []

    for line in grid_text.splitlines():
        day_match = DAY_LINE_RE.match(line)
        if not day_match:
            continue

        day = day_match.group(1)
        day_payload = day_match.group(2).strip()

        if day_payload == "--":
            continue

        entries = [entry.strip() for entry in day_payload.split(" | ") if entry.strip()]
        for entry in entries:
            time_match = TIME_RANGE_RE.search(entry)
            if not time_match:
                continue

            start_min = parse_time_to_minutes(time_match.group(1))
            end_min = parse_time_to_minutes(time_match.group(2))
            label = entry[: time_match.start()].strip()
            meetings.append(Meeting(day=day, label=label, start_min=start_min, end_min=end_min))

    return meetings


def compute_time_score(meetings: List[Meeting]) -> Tuple[float, float, float]:
    if not meetings:
        return 0.0, 0.0, 0.0

    bins = defaultdict(float)
    total_minutes = 0.0

    for meeting in meetings:
        midpoint = meeting.midpoint_min
        duration = float(meeting.duration_min)

        if midpoint < 12 * 60:
            bins["early"] += duration
        elif midpoint < 17 * 60:
            bins["mid"] += duration
        else:
            bins["late"] += duration

        total_minutes += duration

    if total_minutes <= 0:
        return 0.0, 0.0, 0.0

    early = bins["early"]
    mid = bins["mid"]
    late = bins["late"]

    probs = [early / total_minutes, mid / total_minutes, late / total_minutes]
    entropy = -sum(p * math.log(p) for p in probs if p > 0)
    entropy_norm = entropy / math.log(3)
    concentration_index = 1.0 - entropy_norm

    edge_share = (early + late) / total_minutes

    # Weight edge preference (early/late) above pure concentration.
    time_score = 0.65 * edge_share + 0.35 * concentration_index

    return time_score, edge_share, concentration_index


def rank_schedules(raw_text: str, free_weight: float) -> List[ScheduleResult]:
    if not 0.0 <= free_weight <= 1.0:
        raise ValueError("free_weight must be within [0.0, 1.0]")

    results: List[ScheduleResult] = []

    for schedule_id, block in split_schedule_blocks(raw_text):
        meetings = parse_meetings(block)
        meetings_by_day: Dict[str, List[Meeting]] = {day: [] for day in DAY_ORDER}
        for meeting in meetings:
            meetings_by_day[meeting.day].append(meeting)

        free_days = sum(1 for day in WEEKDAYS if len(meetings_by_day[day]) == 0)
        free_ratio = free_days / float(len(WEEKDAYS))

        time_score, edge_share, concentration_index = compute_time_score(meetings)

        overall = free_weight * free_ratio + (1.0 - free_weight) * time_score
        results.append(
            ScheduleResult(
                schedule_id=schedule_id,
                free_days=free_days,
                free_ratio=free_ratio,
                time_score=time_score,
                edge_share=edge_share,
                concentration_index=concentration_index,
                overall_score=overall,
            )
        )

    results.sort(
        key=lambda r: (r.overall_score, r.free_days, r.time_score, -r.schedule_id),
        reverse=True,
    )
    return results


def format_table(results: List[ScheduleResult], top: int | None = None) -> str:
    rows = results[:top] if top else results
    if not rows:
        return "No schedules found."

    header = (
        f"{'Rank':<5} {'Schedule':<10} {'Score':>7} {'FreeDays':>8} "
        f"{'TimeScore':>9} {'Edge':>7} {'Concentr.':>10}"
    )
    divider = "-" * len(header)

    lines = [header, divider]
    for idx, row in enumerate(rows, start=1):
        lines.append(
            f"{idx:<5} "
            f"#{row.schedule_id:<9} "
            f"{row.overall_score:>7.3f} "
            f"{row.free_days:>8d} "
            f"{row.time_score:>9.3f} "
            f"{row.edge_share:>7.3f} "
            f"{row.concentration_index:>10.3f}"
        )

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Rank schedules by free weekdays and by how concentrated class times are "
            "toward early/late day periods."
        )
    )
    parser.add_argument("input_file", type=Path, help="Path to text file with schedules")
    parser.add_argument(
        "--free-weight",
        type=float,
        default=0.6,
        help="Weight for free-day score in [0, 1]. Remaining weight is time score.",
    )
    parser.add_argument("--top", type=int, default=0, help="Show only top N schedules")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    raw_text = args.input_file.read_text(encoding="utf-8")
    results = rank_schedules(raw_text, free_weight=args.free_weight)

    top = args.top if args.top > 0 else None
    print(format_table(results, top=top))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
