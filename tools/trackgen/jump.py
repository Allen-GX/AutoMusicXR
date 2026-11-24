"""One straight airborne segment in track space. Standard library only.

Run as a script for a synthetic two-anchor example. Distance is measured along
the horizontal heading at takeoff; height is relative to takeoff. The model
uses constant vertical gravity and horizontal drag proportional to speed.
"""

from dataclasses import dataclass
import json
import math


@dataclass(frozen=True)
class Jump:
    sample_rate: int
    takeoff_sample: int
    landing_sample: int
    landing_height_m: float
    forward_speed_mps: float
    horizontal_drag_per_s: float = 0.08
    gravity_mps2: float = 9.81

    def __post_init__(self) -> None:
        times = (self.sample_rate, self.takeoff_sample, self.landing_sample)
        if any(type(value) is not int for value in times):
            raise ValueError("Sample rate and sample frames must be integers")
        if self.sample_rate <= 0 or not 0 <= self.takeoff_sample < self.landing_sample:
            raise ValueError("Expected a positive sample rate and ordered anchors")
        values = (self.landing_height_m, self.forward_speed_mps,
                  self.horizontal_drag_per_s, self.gravity_mps2)
        if not all(math.isfinite(value) for value in values):
            raise ValueError("Physics parameters must be finite")
        if self.forward_speed_mps <= 0 or self.horizontal_drag_per_s < 0 or self.gravity_mps2 <= 0:
            raise ValueError("Invalid forward speed, drag or gravity")
        if not 0 < self.launch_vertical_mps < self.gravity_mps2 * self.duration_s:
            raise ValueError("Expected a rise followed by a descending landing")

    @property
    def duration_s(self) -> float:
        return (self.landing_sample - self.takeoff_sample) / self.sample_rate

    @property
    def launch_vertical_mps(self) -> float:
        duration = self.duration_s
        return self.landing_height_m / duration + 0.5 * self.gravity_mps2 * duration

    def state_at(self, sample: int) -> dict[str, float]:
        if type(sample) is not int or not self.takeoff_sample <= sample <= self.landing_sample:
            raise ValueError("Sample must be an integer frame inside this jump")
        elapsed = (sample - self.takeoff_sample) / self.sample_rate
        drag = self.horizontal_drag_per_s
        travel_time = -math.expm1(-drag * elapsed) / drag if drag else elapsed
        return {
            "forward_m": self.forward_speed_mps * travel_time,
            "height_m": elapsed * (self.launch_vertical_mps - 0.5 * self.gravity_mps2 * elapsed),
            "forward_mps": self.forward_speed_mps * math.exp(-drag * elapsed),
            "vertical_mps": self.launch_vertical_mps - self.gravity_mps2 * elapsed,
        }


if __name__ == "__main__":
    jump = Jump(sample_rate=48000, takeoff_sample=24000, landing_sample=72000,
                landing_height_m=0.0, forward_speed_mps=18.0)
    anchors = (jump.takeoff_sample, 48000, jump.landing_sample)
    print(json.dumps([{"sample": frame, **jump.state_at(frame)} for frame in anchors], indent=2))
