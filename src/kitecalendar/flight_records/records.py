"""放飞实绩汇总（反馈依据）。

数据来自 ``field_closures`` 折叠后的当前修订号事件，因此本模块只负责解释，
不再做版本或时间过滤：

* 折叠时已经按对象修订号归位——场次改版（新修订号）后，旧版曝光与放飞结果
  都不会出现在当前信号里，旧实绩自然失效；
* 折叠时已经按查询时刻 ``observed_at <= at`` 过滤——晚于查询时刻的反馈
  无法影响当时的推荐；补录的结果在下一次查询时自然进入排位；
* 只有已经收到放飞结果的曝光才计入成功率分母，已曝光但尚无结果的场次
  保持「待反馈」，不计作失败。
"""
from dataclasses import dataclass


# 成功实绩的排位加成上限，保持在 1 以内，避免反馈分吞掉检索与风窗证据。
BONUS_CEILING = 1.0
# 待反馈场次的轻微折扣置信度：曝光越多但尚无结果，实绩越不能视为成功。
PENDING_DISCOUNT = 0.1


@dataclass(frozen=True)
class FlightRecord:
    exposures: int
    decided: int
    successes: int
    failures: int
    pending: int
    success_rate: float
    bonus: float

    def evidence(self):
        return {
            'exposures': self.exposures,
            'decided_flights': self.decided,
            'successful_flights': self.successes,
            'failed_flights': self.failures,
            'pending_feedback': self.pending,
            'success_rate': round(self.success_rate, 6),
            'ranking_bonus': round(self.bonus, 6),
        }


def _latest_by_receipt(events):
    """同一回执（一次曝光/一条结果）以最后上报为准并去重。"""
    ordered = {}
    for event in events:
        receipt = event.get('receipt')
        if receipt is None:
            continue
        ordered[receipt] = event
    return ordered


def track_record(signal):
    """把一个场次当前修订号下的曝光与结果汇总为可核对的实绩。"""
    exposures = _latest_by_receipt(getattr(signal, 'exposure', []) or [])
    outcomes = _latest_by_receipt(getattr(signal, 'outcome', []) or [])
    decided = {receipt: event for receipt, event in outcomes.items()
               if isinstance(event.get('success'), bool)}
    successes = sum(1 for event in decided.values() if event['success'])
    failures = len(decided) - successes
    pending = len([receipt for receipt in exposures if receipt not in decided])
    decided_count = len(decided)
    success_rate = successes / decided_count if decided_count else 0.0
    bonus = track_bonus(decided_count, successes, pending)
    return FlightRecord(len(exposures), decided_count, successes, failures,
                        pending, success_rate, bonus)


def track_bonus(decided, successes, pending=0):
    """有界实绩加成：成功率乘以置信度，再对待反馈曝光做轻微折扣。"""
    if decided <= 0:
        return 0.0
    confidence = decided / (decided + max(0, pending))
    rate = successes / decided
    bonus = BONUS_CEILING * rate * confidence
    if pending:
        bonus *= 1.0 - PENDING_DISCOUNT
    return round(min(BONUS_CEILING, max(0.0, bonus)), 6)
