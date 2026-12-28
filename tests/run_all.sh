#!/bin/sh
# Все тесты по очереди на копии проекта в /tmp/ct. Печатает провалы, без настоящих публикаций и платежей.
cd /tmp/ct || exit 1
export BOT_TOKEN="${BOT_TOKEN:-42:TEST}"
export PYTHONIOENCODING=utf-8
bad=0
for t in test_lists test_social test_social2 test_social_images test_calendar_themes test_v2_bot test_missing test_reminder test_bot_timers test_bot_book test_diary test_charts test_payanyway test_book test_v2_web test_v2_admin test_help test_privacy test_vk_login test_web_missing test_abuse test_limits test_promo test_promocodes test_launch test_cards_pages test_cards_style test_promo_cards test_vision test_double test_bot_pdf test_meal_order test_extras test_friends test_stars test_audit test_qty test_foodsearch_js test_buttons test_share test_gen test_speed test_job_js test_digest test_combo test_tailor test_audit2 test_mylist test_shelfcook test_kbju test_admin_counters test_admin_links test_noself test_partner_percent test_perf test_portion test_quality test_seobook test_snack test_tgimage test_wake_lock test_nav test_page_speed test_cook_sw test_recipe_quality test_ai_chain test_price_ladder test_fairuse test_health test_backup_offsite test_cover_variants test_recipe_card_groups test_menu_book test_monthly_limits test_menu_score test_ideas test_timezone test_web_watch; do
  out=$(PYTHONIOENCODING=utf-8 timeout 200 /root/Cooking/venv/bin/python /tmp/tests/$t.py 2>&1); rc=$?
  n=$(printf '%s\n' "$out" | grep -c '^PASS')
  f=$(printf '%s\n' "$out" | grep -E '^FAIL|Traceback|Error:' | cut -c1-260 | head -8)
  echo "== $t rc=$rc pass=$n"; [ -n "$f" ] && printf '%s\n' "$f"
  if [ $rc -ne 0 ] || [ -n "$f" ]; then bad=1; fi
done
[ $bad -eq 0 ] || echo "=== ЕСТЬ ПРОВАЛЫ"
exit $bad
