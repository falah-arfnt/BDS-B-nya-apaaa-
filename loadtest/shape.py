"""Profil lonjakan trafik flash sale untuk Locust (Bagian 8.3 PROJECT_SPEC.md)."""

import os
from locust import LoadTestShape


class FlashSaleShape(LoadTestShape):
    """
    Pola beban bertahap:
    1. Baseline : 20 user selama 120 detik
    2. Ramp-up  : 20 -> 300 user selama 60 detik
    3. Spike    : 500 user selama 180 detik
    4. Recovery : 20 user selama 120 detik
    Semua jumlah user dikalikan faktor LOAD_SCALE dari .env.
    """

    def __init__(self) -> None:
        super().__init__()
        self.load_scale = float(os.getenv("LOAD_SCALE", "1.0"))
        self.baseline_users = max(1, round(20 * self.load_scale))
        self.ramp_target_users = max(1, round(300 * self.load_scale))
        self.spike_users = max(1, round(500 * self.load_scale))
        self.recovery_users = max(1, round(20 * self.load_scale))

        self.t_baseline_end = 120
        self.t_ramp_end = 180
        self.t_spike_end = 360
        self.t_recovery_end = 480

    def tick(self):
        run_time = self.get_run_time()
        if run_time < self.t_baseline_end:
            return (self.baseline_users, max(1, self.baseline_users // 4))
        if run_time < self.t_ramp_end:
            progress = (run_time - self.t_baseline_end) / (self.t_ramp_end - self.t_baseline_end)
            users = round(self.baseline_users + progress * (self.ramp_target_users - self.baseline_users))
            return (max(1, users), 10)
        if run_time < self.t_spike_end:
            return (self.spike_users, max(20, self.spike_users // 5))
        if run_time < self.t_recovery_end:
            return (self.recovery_users, max(10, self.spike_users // 5))
        return None
