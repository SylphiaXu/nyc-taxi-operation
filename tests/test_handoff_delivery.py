"""New handoff regression tests: no PostgreSQL, network, credentials or full raw data."""
import copy,json,math,tempfile,unittest
from pathlib import Path
from src.insights.catalog import ROOT,load_catalog,select_hints,peak_tie_notice
from src.handoff.checks import validate_assets,read_csv,compare_zone_result
from scripts.reproduce_handoff_time import aggregate

class InsightScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cards=load_catalog()
        cls.base=dict(service_type='yellow',zone_id=79,location_scope='single_zone',
            year=2025,months=list(range(1,13)),weekdays=[7],hours=[0,1,2,3],
            nonholiday=True,weather_class='all')
    def ids(self,ctx=None,bg=False):
        return {c['id'] for c in select_hints(ctx or self.base,self.cards,100,bg)}
    def changed(self,**updates):return dict(self.base,**updates)
    def city(self,**updates):
        c=self.changed(zone_id=None,location_scope='source_all_pickups',weekdays=[1,2,3,4,5],hours=list(range(24)))
        c.update(updates);return c
    def test_catalog_count_and_unique_ids(self):
        self.assertEqual(len(self.cards),52);self.assertEqual(len({c['id'] for c in self.cards}),52)
    def test_chinese_text_is_preserved(self):
        self.assertIn('全市',self.cards[0]['title_cn'])
        self.assertNotIn('\ufffd',json.dumps(self.cards,ensure_ascii=False))
    def test_weather_candidates_remain_closed(self):
        w=[c for c in self.cards if c['category']=='天气候选']
        self.assertEqual(len(w),3);self.assertTrue(all(not c['published'] for c in w))
    def test_exact_zone_matches(self):self.assertIn('N01',self.ids())
    def test_other_zone_does_not_inherit(self):self.assertNotIn('N01',self.ids(self.changed(zone_id=161),True))
    def test_rain_does_not_inherit_all_weather(self):self.assertNotIn('N01',self.ids(self.changed(weather_class='rain'),True))
    def test_mixed_service_is_rejected(self):self.assertEqual(self.ids(self.changed(service_type='yellow+green')),set())
    def test_wrong_year_is_rejected(self):self.assertNotIn('N01',self.ids(self.changed(year=2026),True))
    def test_single_hour_is_not_exact_window(self):self.assertNotIn('N01',self.ids(self.changed(hours=[1])))
    def test_single_hour_background_is_labeled(self):
        r=select_hints(self.changed(hours=[1]),self.cards,100,True)
        c=next(c for c in r if c['id']=='N01');self.assertEqual(c['match_type'],'background')
        self.assertIn('不是当前筛选统计',c['display_badge'])
    def test_single_date_flag_is_not_exact(self):self.assertNotIn('N01',self.ids(self.changed(date_specific=True)))
    def test_literal_date_is_not_exact_even_without_flag(self):
        self.assertNotIn('N01',self.ids(self.changed(date='2025-01-05')))
        self.assertIn('N01',self.ids(self.changed(date='2025-01-05'),True))
    def test_inconsistent_literal_date_is_rejected(self):
        self.assertNotIn('N01',self.ids(self.changed(date='2026-01-04'),True))
        self.assertNotIn('N01',self.ids(self.changed(date='not-a-date'),True))
    def test_partial_date_range_is_not_exact_annual_result(self):
        c=self.changed(start_date='2025-01-05',end_date='2025-12-31')
        self.assertNotIn('N01',self.ids(c));self.assertIn('N01',self.ids(c,True))
    def test_full_date_range_can_be_exact(self):
        self.assertIn('N01',self.ids(self.changed(start_date='2025-01-01',end_date='2025-12-31')))
    def test_incomplete_or_cross_year_range_is_rejected(self):
        self.assertNotIn('N01',self.ids(self.changed(start_date='2025-01-01'),True))
        self.assertNotIn('N01',self.ids(self.changed(start_date='2025-01-01',end_date='2026-01-01'),True))
    def test_extra_filters_require_new_evidence(self):self.assertEqual(self.ids(self.changed(extra_filters=True),True),set())
    def test_nyc_only_does_not_inherit_source_all(self):self.assertEqual(self.ids(self.city(location_scope='nyc_only'),True),set())
    def test_green_north_and_south_match_opposite_cards(self):
        c=self.changed(service_type='green',zone_id=74,weekdays=[6,7],hours=[20,21,22,23])
        self.assertIn('N08',self.ids(c));self.assertNotIn('N09',self.ids(c))
        self.assertIn('N09',self.ids(dict(c,zone_id=75)));self.assertNotIn('N08',self.ids(dict(c,zone_id=75)))
    def test_peak_requires_hourly_profile_view(self):
        self.assertNotIn('N11',self.ids(self.city(),True))
        self.assertIn('N11',self.ids(self.city(view='hourly_profile'),True))
    def test_peak_not_pushed_into_early_morning_only(self):
        self.assertNotIn('N11',self.ids(self.city(view='hourly_profile',hours=[4,5,6]),True))
    def test_year_snapshot_needs_period_view(self):
        c=self.city(year=2026,months=list(range(1,10)))
        self.assertNotIn('N16',self.ids(c,True))
        self.assertIn('N16',self.ids(dict(c,view='period_comparison')))
    def test_month_subset_is_period_background(self):
        c=self.city(year=2026,months=[8],view='period_comparison')
        self.assertNotIn('N16',self.ids(c))
        self.assertIn('N16',self.ids(c,True))
    def test_summer_reversal_not_pushed_into_january(self):
        c=self.city(year=2026,months=[1],hours=[4,5,6],view='period_comparison')
        self.assertNotIn('N18',self.ids(c,True))
        self.assertIn('N18',self.ids(dict(c,months=[8]),True))
    def test_month_pair_is_not_transferred_to_another_year(self):
        c=self.city(months=[5,8],hours=[18])
        self.assertIn('N13',self.ids(c));self.assertNotIn('N13',self.ids(dict(c,year=2026),True))
    def test_holiday_overview_requires_mode_and_view(self):
        c=self.city(nonholiday=False,weekdays=list(range(1,8)),hours=[7,8,9],view='holiday_overview',calendar_mode='federal_holiday')
        self.assertIn('N20',self.ids(c))
        self.assertNotIn('N20',self.ids(dict(c,calendar_mode='all')))
        self.assertNotIn('N20',self.ids(dict(c,date='2025-01-02',date_specific=True),True))
    def test_exact_holiday_only_matches_its_date(self):
        c=self.city(nonholiday=False,months=[1],weekdays=[3],hours=[0,1,2,3],date='2025-01-01')
        self.assertIn('H1',self.ids(c));self.assertNotIn('H1',self.ids(dict(c,date='2025-01-08'),True))
    def test_exact_holiday_does_not_match_a_whole_month_range(self):
        c=self.city(nonholiday=False,months=[1],weekdays=[3],hours=[0,1,2,3],date='2025-01-01',start_date='2025-01-01',end_date='2025-01-31')
        self.assertNotIn('H1',self.ids(c,True))
    def test_near_tie_snapshot_does_not_transfer_to_march(self):
        c=self.city(service_type='green',year=2026,months=[2],hours=[16,17],view='hourly_profile')
        self.assertIn('N21',self.ids(c));self.assertNotIn('N21',self.ids(dict(c,months=[3]),True))
    def test_invalid_context_lists_are_rejected(self):
        for updates in [dict(months=[13]),dict(hours=[24]),dict(weekdays=[0]),dict(hours=[1,1]),dict(months='all')]:
            self.assertEqual(self.ids(self.changed(**updates),True),set())
    def test_maximum_and_missing_fields(self):
        self.assertLessEqual(len(select_hints(self.base,self.cards,2,True)),2)
        self.assertEqual(select_hints(self.base,self.cards,0,True),[])
        c=dict(self.base);del c['location_scope'];self.assertEqual(select_hints(c,self.cards),[])
    def test_dynamic_tie_warning_uses_samples(self):
        r=peak_tie_notice([dict(hour=16,hours=19,pickup_rate=118),dict(hour=17,hours=19,pickup_rate=2236/19)])
        self.assertLess(r['gap_pct'],0.3)
        self.assertIsNone(peak_tie_notice([dict(hour=16,hours=1,pickup_rate=118),dict(hour=17,hours=1,pickup_rate=117)]))
        self.assertIsNone(peak_tie_notice([dict(hour=16,hours=20,pickup_rate=100),dict(hour=17,hours=20,pickup_rate=70)]))
    def test_catalog_rejects_duplicates_and_damaged_text(self):
        for cards in [[self.cards[0],self.cards[0]],[dict(self.cards[0],title_cn='bad\ufffd')]]:
            with tempfile.TemporaryDirectory() as td:
                path=Path(td)/'catalog.json';path.write_text(json.dumps(cards),encoding='utf-8')
                with self.assertRaises(ValueError):load_catalog(path)

class HandoffAssetTests(unittest.TestCase):
    def test_default_acceptance_is_explicitly_offline(self):
        result=validate_assets();self.assertEqual(result['status'],'PASS')
        self.assertFalse(result['database_checked']);self.assertEqual(result['verified_sample_zones'],262)
    def test_missing_assets_fail_clearly(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaisesRegex(ValueError,'Missing handoff file'):validate_assets(td)
    def test_frozen_sample_is_order_independent(self):
        rows=read_csv(ROOT/'reports/database/actual_zone_query.csv')
        self.assertEqual(compare_zone_result(rows[::-1],rows)['zones'],262)
    def test_sample_metric_change_is_detected(self):
        rows=read_csv(ROOT/'reports/database/actual_zone_query.csv');changed=copy.deepcopy(rows)
        changed[0]['trip_count']=str(int(changed[0]['trip_count'])+1)
        with self.assertRaises(ValueError):compare_zone_result(changed,rows)
    def test_missing_and_duplicate_zones_are_detected(self):
        rows=read_csv(ROOT/'reports/database/actual_zone_query.csv')
        with self.assertRaises(ValueError):compare_zone_result(rows[:-1],rows)
        with self.assertRaises(ValueError):compare_zone_result(rows+[rows[0]],rows)
    def test_null_floats_match_saved_empty_values(self):
        rows=read_csv(ROOT/'reports/database/actual_zone_query.csv');actual=copy.deepcopy(rows)
        for r in actual:
            for k,v in list(r.items()):
                if v=='':r[k]=None
        self.assertEqual(compare_zone_result(actual,rows)['status'],'PASS')
    def test_time_reproduction_uses_exposure_weights(self):
        rows=read_csv(ROOT/'data/sample/handoff/monthly_time_profile.csv')
        a=aggregate(rows,'yellow',2026,range(1,10),range(24));b=aggregate(rows,'yellow',2025,range(1,10),range(24))
        self.assertEqual(a['hours'],4512);self.assertEqual(b['hours'],4512)
        self.assertAlmostEqual((a['pickup_rate']/b['pickup_rate']-1)*100,-5.745737121156513,places=8)
    def test_month_comparison_matches_card_evidence(self):
        rows=read_csv(ROOT/'data/sample/handoff/monthly_time_profile.csv')
        a=aggregate(rows,'yellow',2025,[5],[18]);b=aggregate(rows,'yellow',2025,[8],[18])
        self.assertAlmostEqual((a['pickup_rate']/b['pickup_rate']-1)*100,38.01093897654708,places=8)
    def test_yellow_monthly_peak_position_is_reproduced(self):
        rows=read_csv(ROOT/'data/sample/handoff/monthly_time_profile.csv')
        for year,n in [(2025,12),(2026,9)]:
            for month in range(1,n+1):
                selected=[r for r in rows if r['service']=='yellow' and int(r['year'])==year and int(r['month'])==month]
                peak=max(selected,key=lambda r:float(r['trips'])/int(r['hours']))
                self.assertEqual(int(peak['hour']),18)

if __name__=='__main__':unittest.main()

