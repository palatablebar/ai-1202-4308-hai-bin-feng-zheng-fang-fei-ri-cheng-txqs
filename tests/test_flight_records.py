from kitecalendar.flight_records import track_record, track_bonus
from kitecalendar.field_closures.contracts import Signal
from tests import Workspace


class TestTrackRecord(Workspace):
    def test_pending_exposure_is_not_a_failure(self):
        signal = Signal(exposure=[{'receipt': 'r1', 'at': 1}, {'receipt': 'r2', 'at': 2}])
        record = track_record(signal)
        self.assertEqual((record.exposures, record.decided, record.successes, record.failures, record.pending),
                         (2, 0, 0, 0, 2))
        self.assertEqual(record.success_rate, 0.0)
        # 没有已裁决的放飞结果时不产生加成，也不会被当成失败而扣分。
        self.assertEqual(record.bonus, 0.0)

    def test_success_rate_uses_only_decided_flights(self):
        signal = Signal(exposure=[{'receipt': 'r1', 'at': 1}, {'receipt': 'r2', 'at': 2}, {'receipt': 'r3', 'at': 3}],
                        outcome=[{'receipt': 'r1', 'success': True, 'at': 4},
                                 {'receipt': 'r2', 'success': False, 'at': 5}])
        record = track_record(signal)
        self.assertEqual(record.decided, 2)
        self.assertEqual(record.successes, 1)
        self.assertEqual(record.pending, 1)
        self.assertAlmostEqual(record.success_rate, 0.5)
        self.assertGreater(record.bonus, 0.0)
        self.assertLessEqual(record.bonus, 1.0)

    def test_replayed_receipt_is_counted_once(self):
        signal = Signal(exposure=[{'receipt': 'r1', 'at': 1}, {'receipt': 'r1', 'at': 2}],
                        outcome=[{'receipt': 'r1', 'success': True, 'at': 3},
                                 {'receipt': 'r1', 'success': True, 'at': 4}])
        record = track_record(signal)
        self.assertEqual((record.exposures, record.decided, record.successes), (1, 1, 1))
        self.assertEqual(record.bonus, track_bonus(1, 1))

    def test_bonus_is_bounded_and_rewards_success(self):
        self.assertEqual(track_bonus(0, 0), 0.0)
        self.assertLess(track_bonus(2, 1), track_bonus(2, 2))
        self.assertLessEqual(track_bonus(10, 10), 1.0)


class TestFlightRecordRanking(Workspace):
    """首屏推荐中的放飞实绩排位（端到端，经过登记/发布/信号/查询全链路）。"""

    def venue(self, key, beach):
        return {'key': key, 'revision': 1, 'label': key, 'body': '海岸 风筝 放飞场',
                'market': 'shore', 'group': beach, 'opens': self.at - 3600, 'closes': self.at + 7200,
                'audience': ['reader', 'reviewer'], 'tags': ['海岸', '风筝'],
                'fields': {'beach': beach, 'gust_kmh': 18.0, 'cross_kmh': 6.0, 'length_m': 28,
                           'family': True, 'announced': self.at - 100, 'wind_code': 'NW'}}

    def install_two_venues(self):
        rows = [self.venue('legacy-field', 'north'), self.venue('fresh-field', 'east')]
        staged = self.desk.stage({'batch': 'venues', 'rows': rows})
        self.desk.release({'batch': staged['batch'], 'expected': 0, 'aliases': self.case['aliases'], 'at': self.at})

    def front_page(self, request_id='rank-query', limit=1, at=None):
        query = {'at': self.at if at is None else at, 'request': request_id,
                 'query': '查 海岸 风筝', 'limit': limit,
                 'facts': {'forecast_ttl': 1800, 'kids': True, 'max_gust_kmh': 27.0,
                           'max_cross_kmh': 10.0, 'min_line_m': 20, 'per_beach': 2}}
        return self.desk.lookup(query, self.reader)

    def exposure(self, target, receipt, at, arm='front_page'):
        return {'event': 'exp-' + receipt, 'kind': 'exposure', 'target': target, 'revision': 1,
                'at': at, 'data': {'receipt': receipt, 'arm': arm, 'propensity': 0.5}}

    def outcome(self, target, receipt, at, success, event_id=None):
        return {'event': event_id or ('out-' + receipt), 'kind': 'outcome', 'target': target,
                'revision': 1, 'at': at, 'data': {'receipt': receipt, 'success': success}}

    def test_equal_venues_have_a_deterministic_baseline_order(self):
        self.install_two_venues()
        result = self.front_page(limit=2)
        self.assertEqual([row['key'] for row in result['rows']], ['fresh-field', 'legacy-field'])

    def test_successful_record_wins_the_only_front_page_slot(self):
        # 只剩一个位置：老场次有成功放飞记录，新场次没有实绩，位置应给老场次。
        self.install_two_venues()
        for index in range(3):
            receipt = f'r{index}'
            self.desk.update(self.exposure('legacy-field', receipt, self.at - 30 + index))
            self.desk.update(self.outcome('legacy-field', receipt, self.at - 10 + index, True))
        result = self.front_page(limit=1)
        self.assertEqual([row['key'] for row in result['rows']], ['legacy-field'])
        winner = result['rows'][0]
        evidence = winner['details']['flight_record']
        self.assertEqual(evidence['successful_flights'], 3)
        self.assertEqual(evidence['failed_flights'], 0)
        self.assertEqual(evidence['pending_feedback'], 0)
        self.assertGreater(evidence['ranking_bonus'], 0.0)
        # 反馈依据随首屏推荐一起出具，可逐条核对。
        self.assertEqual(result['flight_program']['feedback_evidence']['legacy-field'], evidence)

    def test_exposure_without_outcome_is_neither_failure_nor_boost(self):
        # 场次已有曝光但还没收到放飞结果：不计作失败，也不获得实绩加成。
        self.install_two_venues()
        self.desk.update(self.exposure('legacy-field', 'pending-r', self.at - 20))
        result = self.front_page(limit=2)
        legacy = next(row for row in result['rows'] if row['key'] == 'legacy-field')
        evidence = legacy['details']['flight_record']
        self.assertEqual(evidence['exposures'], 1)
        self.assertEqual(evidence['pending_feedback'], 1)
        self.assertEqual(evidence['successful_flights'], 0)
        self.assertEqual(evidence['failed_flights'], 0)
        self.assertEqual(evidence['ranking_bonus'], 0.0)
        # 没有实绩分介入时，原始确定性次序保持不变。
        self.assertEqual([row['key'] for row in result['rows']], ['fresh-field', 'legacy-field'])

    def test_revision_change_invalidates_legacy_exposure_and_outcomes(self):
        # 场次改版（修订号前进）后，旧版曝光与放飞结果全部失效，实绩清零。
        self.install_two_venues()
        self.desk.update(self.exposure('legacy-field', 'old-r', self.at - 30))
        self.desk.update(self.outcome('legacy-field', 'old-r', self.at - 20, True))
        boosted = self.front_page(request_id='before-revision', limit=1)
        self.assertEqual([row['key'] for row in boosted['rows']], ['legacy-field'])

        revised = {**self.venue('legacy-field', 'north'), 'revision': 2, 'label': 'legacy-field-2'}
        staged = self.desk.stage({'batch': 'revision', 'rows': [revised]})
        self.desk.release({'batch': staged['batch'], 'expected': 1, 'at': self.at})
        after = self.front_page(request_id='after-revision', limit=1)
        self.assertEqual([row['key'] for row in after['rows']], ['fresh-field'])
        legacy = next(row for row in after['rows'] if row['key'] == 'legacy-field') if any(
            row['key'] == 'legacy-field' for row in after['rows']) else None
        # 老场次即便仍在候选中，也不再携带任何旧实绩。
        if legacy is not None:
            self.assertNotIn('flight_record', legacy['details'])

    def test_feedback_after_query_time_cannot_change_that_recommendation(self):
        # 晚于查询时刻的反馈不影响当时的推荐；补录后下一次查询才改变排位。
        self.install_two_venues()
        first = self.front_page(request_id='moment-one', limit=1, at=self.at)
        self.assertEqual([row['key'] for row in first['rows']], ['fresh-field'])
        # 反馈时刻晚于上面的查询时刻。
        self.desk.update(self.exposure('legacy-field', 'late-r', self.at + 5))
        self.desk.update(self.outcome('legacy-field', 'late-r', self.at + 6, True))
        # 以原查询时刻重放，结论必须保持一致（反馈被时间过滤挡住）。
        replay = self.front_page(request_id='moment-two', limit=1, at=self.at)
        self.assertEqual([row['key'] for row in replay['rows']], ['fresh-field'])
        # 推进到反馈之后再查询，补录的成功结果开始影响新回执的排位。
        later = self.front_page(request_id='moment-three', limit=1, at=self.at + 60)
        self.assertEqual([row['key'] for row in later['rows']], ['legacy-field'])
        self.assertEqual(later['rows'][0]['details']['flight_record']['successful_flights'], 1)
