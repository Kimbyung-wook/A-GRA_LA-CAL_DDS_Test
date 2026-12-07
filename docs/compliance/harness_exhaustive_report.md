# LA-CAL Compliance Report

Generated: 2026-12-07T13:29:28.490514+09:00

## Summary

| Metric | Count |
|--------|-------|
| Total CERTs tracked | 14 |
| Passed | 14 |
| Failed | 0 |
| Skipped | 0 |
| Errors | 0 |
| Not Tested | 0 |

## CERT Traceability Matrix

| CERT ID | Status | Test | Duration | Details |
|---------|--------|------|----------|---------|
| LACAL-000001 | ✅ PASS | tests.cert.test_connection::test_websocket_connection_succeeds | 0.168s | — |
| LACAL-000002 | ✅ PASS | tests.cert.test_websocket::test_server_upgrade_response | 0.005s | — |
| LACAL-000003 | ✅ PASS | tests.cert.test_connection::test_server_sets_owp_subprotocol_header | 0.003s | — |
| LACAL-000004 | ✅ PASS | tests.cert.test_websocket::test_missing_subprotocol_returns_http_400 | 0.028s | — |
| LACAL-000005 | ✅ PASS | tests.cert.test_connection::test_server_supports_owp_subprotocol | 0.007s | — |
| LACAL-000006 | ✅ PASS | tests.cert.test_message_validation::test_message_format_enforcement | 1.099s | — |
| LACAL-000007 | ✅ PASS | tests.cert.test_errors::test_err_unsupported_version | 0.028s | — |
| LACAL-000008 | ✅ PASS | tests.cert.test_publish::test_pub_valid_message_accepted | 0.046s | — |
| LACAL-000009 | ✅ PASS | tests.cert.test_subscribe::test_sub_valid_subscription_returns_ok | 0.007s | — |
| LACAL-000010 | ✅ PASS | tests.cert.test_subscribe::test_unsub_valid_subscription_returns_ok | 0.010s | — |
| LACAL-000011 | ✅ PASS | tests.cert.test_handshake::test_info_required_fields | 0.004s | — |
| LACAL-000012 | ✅ PASS | tests.cert.test_receive_validation::test_valid_pub_delivered_intact | 0.032s | — |
| LACAL-000013 | ✅ PASS | tests.cert.test_handshake::test_verbose_ok_precedes_info | 0.033s | — |
| LACAL-000014 | ✅ PASS | tests.cert.test_errors::test_err_unsupported_version | 0.028s | — |
