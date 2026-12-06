"""Small deterministic resource policy for one local SU(3) run."""

from __future__ import annotations

from dataclasses import dataclass
import os


GIB = 1024 ** 3


def configure_single_thread_numeric_kernels() -> None:
    """Prevent nested BLAS parallelism inside the process pool."""

    for name in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ):
        os.environ[name] = "1"


def _total_memory_bytes() -> int:
    try:
        return int(os.sysconf("SC_PAGE_SIZE")) * int(os.sysconf("SC_PHYS_PAGES"))
    except (AttributeError, OSError, TypeError, ValueError):
        return 16 * GIB


@dataclass(frozen=True)
class ResourcePolicy:
    logical_cores: int
    total_memory_bytes: int
    memory_limit_bytes: int

    @classmethod
    def local(cls, *, memory_fraction: float = 0.75) -> "ResourcePolicy":
        if not 0.25 <= float(memory_fraction) <= 0.90:
            raise ValueError("memory_fraction must be between 0.25 and 0.90")
        total = _total_memory_bytes()
        return cls(
            logical_cores=max(1, int(os.cpu_count() or 1)),
            total_memory_bytes=total,
            memory_limit_bytes=max(GIB, int(total * float(memory_fraction))),
        )

    def workers_for(
        self,
        task_count: int,
        *,
        estimated_worker_bytes: int = 4 * GIB,
        retained_parent_bytes: int = 0,
    ) -> int:
        if task_count <= 0:
            return 1
        available = max(
            estimated_worker_bytes,
            self.memory_limit_bytes - max(0, int(retained_parent_bytes)),
        )
        memory_workers = max(1, available // max(GIB, int(estimated_worker_bytes)))
        return max(
            1,
            min(self.logical_cores, int(task_count), int(memory_workers)),
        )

    def as_dict(self) -> dict[str, int]:
        return {
            "logical_cores": self.logical_cores,
            "total_memory_bytes": self.total_memory_bytes,
            "memory_limit_bytes": self.memory_limit_bytes,
        }


__all__ = ["ResourcePolicy", "configure_single_thread_numeric_kernels"]
