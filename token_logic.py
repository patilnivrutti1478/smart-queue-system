from collections import deque
import csv
from datetime import date, datetime
import heapq
import os


class TokenEngine:

    def __init__(
        self,
        default_service_mins: float = 5.0,
        window_size: int = 20,
        csv_path: str = "records/token_log.csv",
        records_dir: str = "records",
        user_tag: str = "default",
    ):
        self.default_service_mins = default_service_mins
        self.window_size = window_size
        self.user_tag = user_tag
        self.records_dir = records_dir
        self.csv_path = csv_path

        self.active_date = date.today()
        self.regular_queue = deque()
        self.priority_heap = []
        self.tokens = {}
        self.completed_history = []
        self.service_durations = deque(maxlen=window_size)
        self.current_token = None
        self._counter = 0
        self._seq = 0

        self._init_storage()
        self._load_today_if_exists()

    def _daily_history_path(self, day: date | None = None) -> str:
        target_day = day or self.active_date
        os.makedirs(self.records_dir, exist_ok=True)
        return os.path.join(
            self.records_dir,
            f"history_{self.user_tag}_{target_day.isoformat()}.csv",
        )

    def _init_storage(self):
        os.makedirs(self.records_dir, exist_ok=True)
        folder = os.path.dirname(self.csv_path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        if not os.path.exists(self.csv_path):
            with open(self.csv_path, mode="w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "date",
                    "token_id",
                    "name",
                    "service_type",
                    "priority",
                    "arrived_at",
                    "completed_at",
                    "wait_mins",
                    "service_mins",
                ])

    def _ensure_daily_file(self, path: str):
        if not os.path.exists(path):
            with open(path, mode="w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "date",
                    "token_id",
                    "name",
                    "service_type",
                    "priority",
                    "arrived_at",
                    "completed_at",
                    "wait_mins",
                    "service_mins",
                ])

    def _load_today_if_exists(self):
        self.regular_queue.clear()
        self.priority_heap.clear()
        self.tokens.clear()
        self.completed_history.clear()
        self.service_durations.clear()
        self.current_token = None
        self._counter = 0
        self._seq = 0

        today_path = self._daily_history_path(self.active_date)
        if not os.path.exists(today_path):
            return

        max_num = 0
        with open(today_path, mode="r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                tid = (row.get("token_id") or "").strip()
                if tid.startswith("T-") and tid[2:].isdigit():
                    max_num = max(max_num, int(tid[2:]))

                try:
                    prio = int(row.get("priority", 3))
                except ValueError:
                    prio = 3
                try:
                    wait_mins = float(row.get("wait_mins", 0.0))
                except ValueError:
                    wait_mins = 0.0
                try:
                    service_mins = float(
                        row.get("service_mins", self.default_service_mins)
                    )
                except ValueError:
                    service_mins = self.default_service_mins

                entry = {
                    "date": row.get("date") or self.active_date.isoformat(),
                    "token_id": tid,
                    "name": row.get("name") or "Walk-in",
                    "service_type": row.get("service_type") or "Patient Entry",
                    "priority": prio,
                    "status": "COMPLETED",
                    "arrived_at_str": row.get("arrived_at") or "",
                    "completed_at_str": row.get("completed_at") or "",
                    "wait_mins": wait_mins,
                    "service_mins": service_mins,
                }
                self.completed_history.append(entry)
                self.service_durations.append(service_mins)

        self._counter = max_num
        self._seq = max_num

    def set_records_dir(self, new_dir: str, base_dir: str = "."):
        clean_dir = (new_dir or "").strip()
        if not clean_dir:
            return
        if not os.path.isabs(clean_dir):
            clean_dir = os.path.abspath(os.path.join(base_dir, clean_dir))
        self.records_dir = clean_dir
        self.csv_path = os.path.join(
            self.records_dir, f"token_log_{self.user_tag}.csv"
        )
        self.active_date = date.today()
        self._init_storage()
        self._load_today_if_exists()

    def _reset_for_new_day(self, new_day: date):
        self.active_date = new_day
        self._init_storage()
        self._load_today_if_exists()

    def check_date_rollover(self):
        today = date.today()
        if today != self.active_date:
            self._reset_for_new_day(today)

    def _log_completed(self, token: dict, service_mins: float):
        now = datetime.now()
        started = token.get("started_at") or token["arrived_at"]
        wait_mins = round(
            max((started - token["arrived_at"]).total_seconds() / 60.0, 0.0), 2
        )
        day_str = now.strftime("%Y-%m-%d")
        arrived_str = token["arrived_at"].strftime("%Y-%m-%d %H:%M:%S")
        completed_str = now.strftime("%Y-%m-%d %H:%M:%S")

        row = [
            day_str,
            token["token_id"],
            token["name"],
            token["service_type"],
            token["priority"],
            arrived_str,
            completed_str,
            wait_mins,
            service_mins,
        ]

        self._init_storage()
        with open(self.csv_path, mode="a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(row)

        daily_path = self._daily_history_path(self.active_date)
        self._ensure_daily_file(daily_path)
        with open(daily_path, mode="a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(row)

        self.completed_history.append({
            "date": day_str,
            "token_id": token["token_id"],
            "name": token["name"],
            "service_type": token["service_type"],
            "priority": token["priority"],
            "status": "COMPLETED",
            "arrived_at_str": arrived_str,
            "completed_at_str": completed_str,
            "wait_mins": wait_mins,
            "service_mins": service_mins,
        })

    def add_token(
        self, name: str, service_type: str = "Patient Entry", priority: int = 3
    ) -> dict:
        self.check_date_rollover()
        self._counter += 1
        self._seq += 1
        token_id = f"T-{self._counter:03d}"
        now = datetime.now()

        record = {
            "token_id": token_id,
            "name": name.strip() or "Walk-in",
            "service_type": service_type,
            "priority": int(priority),
            "status": "WAITING",
            "arrived_at": now,
            "arrived_time_str": now.strftime("%Y-%m-%d %H:%M:%S"),
            "started_at": None,
        }
        self.tokens[token_id] = record

        if record["priority"] in (1, 2):
            heapq.heappush(
                self.priority_heap, (record["priority"], self._seq, token_id)
            )
        else:
            self.regular_queue.append(token_id)

        return record

    def avg_service_time(self) -> float:
        self.check_date_rollover()
        if not self.service_durations:
            return self.default_service_mins
        return round(sum(self.service_durations) / len(self.service_durations), 2)

    def _pop_next_waiting_id(self):
        while self.priority_heap:
            _, _, tid = heapq.heappop(self.priority_heap)
            if tid in self.tokens and self.tokens[tid]["status"] == "WAITING":
                return tid

        while self.regular_queue:
            tid = self.regular_queue.popleft()
            if tid in self.tokens and self.tokens[tid]["status"] == "WAITING":
                return tid

        return None

    def complete_current(self):
        self.check_date_rollover()
        if self.current_token is None:
            return None

        prev = self.tokens[self.current_token]
        prev["status"] = "COMPLETED"
        if prev["started_at"]:
            elapsed_mins = max(
                (datetime.now() - prev["started_at"]).total_seconds() / 60.0,
                0.5,
            )
        else:
            elapsed_mins = self.default_service_mins

        elapsed_mins = round(elapsed_mins, 2)
        self.service_durations.append(elapsed_mins)
        self._log_completed(prev, elapsed_mins)
        self.current_token = None
        return prev

    def serve_next(self):
        self.check_date_rollover()
        if self.current_token is not None:
            self.complete_current()

        next_id = self._pop_next_waiting_id()
        if next_id is None:
            return None

        self.tokens[next_id]["status"] = "SERVING"
        self.tokens[next_id]["started_at"] = datetime.now()
        self.current_token = next_id
        return self.tokens[next_id]

    def cancel_token(self, token_id: str) -> bool:
        self.check_date_rollover()
        token = self.tokens.get(token_id.upper().strip())
        if token and token["status"] == "WAITING":
            token["status"] = "CANCELLED"
            return True
        return False

    def lookup_token(self, token_id: str):
        self.check_date_rollover()
        tid = token_id.upper().strip()
        token = self.tokens.get(tid)
        if not token:
            for item in reversed(self.completed_history):
                if item["token_id"] == tid:
                    return {**item, "position_ahead": 0, "est_wait_mins": 0.0}
            return None

        for item in self.get_queue_snapshot():
            if item["token_id"] == tid:
                return item

        return {**token, "position_ahead": 0, "est_wait_mins": 0.0}

    def get_queue_snapshot(self) -> list:
        self.check_date_rollover()
        ordered_ids = [
            item[2] for item in sorted(self.priority_heap)
        ] + list(self.regular_queue)
        avg_mins = self.avg_service_time()
        snapshot = []

        pos = 0
        for tid in ordered_ids:
            token = self.tokens.get(tid)
            if token and token["status"] == "WAITING":
                snapshot.append({
                    **token,
                    "position_ahead": pos,
                    "est_wait_mins": round(pos * avg_mins, 1),
                })
                pos += 1
        return snapshot

    def get_today_history(self) -> list:
        self.check_date_rollover()
        return list(reversed(self.completed_history))

    def list_history_dates(self) -> list[str]:
        self.check_date_rollover()
        if not os.path.exists(self.records_dir):
            return []
        prefix = f"history_{self.user_tag}_"
        dates = []
        for fname in os.listdir(self.records_dir):
            if fname.startswith(prefix) and fname.endswith(".csv"):
                day_part = fname[len(prefix) : -4]
                dates.append(day_part)
        return sorted(dates, reverse=True)

    def get_history_by_date(self, day_str: str) -> list[dict]:
        self.check_date_rollover()
        clean_day = "".join(ch for ch in (day_str or "") if ch.isdigit() or ch == "-")
        if not clean_day:
            return self.get_today_history()

        target_path = os.path.join(
            self.records_dir, f"history_{self.user_tag}_{clean_day}.csv"
        )
        if not os.path.exists(target_path):
            return []

        rows = []
        with open(target_path, mode="r", newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                rows.append(r)
        return list(reversed(rows))

    def get_stats(self) -> dict:
        self.check_date_rollover()
        completed_count = len(self.completed_history)
        waiting_count = sum(
            1 for t in self.tokens.values() if t["status"] == "WAITING"
        )
        serving_count = 1 if self.current_token else 0
        total_today = max(
            len(self.tokens), completed_count + waiting_count + serving_count
        )
        return {
            "date": self.active_date.isoformat(),
            "total_issued": total_today,
            "waiting": waiting_count,
            "completed": completed_count,
            "avg_service_mins": self.avg_service_time(),
        }