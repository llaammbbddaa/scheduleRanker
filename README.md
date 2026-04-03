# Schedule Ranker

Ranks schedules from a text export using two criteria:

- Number of free weekdays (Monday-Friday)
- Whether classes are concentrated in early/late periods instead of spread randomly

## Scoring Model

The program computes:

- `free_ratio = free_weekdays / 5`
- `time_score = 0.65 * edge_share + 0.35 * concentration_index`

Where:

- `edge_share` is the fraction of class time in early (< 12:00) or late (>= 17:00) periods
- `concentration_index` is `1 - normalized_entropy(early, mid, late)`

Final score:

- `overall = free_weight * free_ratio + (1 - free_weight) * time_score`

Default `free_weight` is `0.6`.

## Usage

```bash
python3 schedule_ranker.py sample_schedules.txt
```

Show only top N schedules:

```bash
python3 schedule_ranker.py sample_schedules.txt --top 5
```

Tune weight on free days:

```bash
python3 schedule_ranker.py sample_schedules.txt --free-weight 0.7
```

## Input Format

The parser expects schedule blocks starting with:

- `Schedule #<id>`

And reads class times from the `Weekly Grid` day lines, for example:

- `Mo: ... 11:30AM-12:45PM | ...`
- `Fr: --`
