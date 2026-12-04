# Tiến độ tích hợp Monitoring và công việc còn lại

Cập nhật 04/12/2026. Dev/OIDC đã được người dùng commit tại `05f6d41`. Monitoring main
`8675abe` đã merge vào feature bằng `ef42496`; các sửa tích hợp bổ sung còn local chưa
commit. Không push, merge vào main, thay GitHub Settings hoặc thao tác AWS thật.
Audit untracked được bảo toàn, không stage chung.

## Checklist baseline đã xử lý ở source local

- [x] Kiểm tra status, HEAD, origin/main và remote SHA trước merge; đúng chiều vào feature.
- [x] Giữ Core/Add-ons dev, hai roles/boundaries, main-only, hai Environments và security gates.
- [x] Ghép analysis rules trong validate.py cùng rules OIDC/permissions/concurrency/gates;
  regression và mutation tests kiểm cả hai, strict YAML từ chối analysis trùng.
- [x] Ownership: provisioner triển khai SM/AT/dashboard sau Add-ons/CRDs/RBAC, trước app.
  Helper mặc định render local; explicit server dry-run/apply thuộc operator.
- [x] Preflight đọc SM/AT source/live spec, Prometheus query API; Deployer chỉ thêm GET
  theo resourceNames, không tạo Monitoring hoặc đọc Secrets. Terraform RBAC chờ namespace.
- [x] Review endpoint, labels/port, Prometheus selectors và Grafana sidecar ở chart pin.
- [x] Giữ query/ngưỡng của Minh. Tests chứng minh fallback có thể pass khi mất metrics/
  traffic; CI yêu cầu scrape UP, metrics, current-revision RPS và measurement sau window 2m.
- [x] Path filters monitoring/** và app/access/instrumentation kích hoạt infra CI read-only;
  app publish filters không mở rộng để tránh publish chỉ vì sửa Monitoring.
- [x] Phân biệt Ready/manual pause, CI evidence và background AnalysisRun hoàn tất. Không
  chờ vô hạn Successful tại pause, không auto-promote hoặc tự undo khi CI timeout/fail.
- [x] Local regression bootstrap/writer/release/deploy-existing, missing prerequisites,
  no traffic, stale/gapped evidence, analysis fail, manifest/schema và rollout guards.
- [x] Sửa README/tests theo trạng thái đã tích hợp; patch giữ làm lịch sử, không chạy lại.
- [x] Cleanup app → custom Monitoring objects → Add-ons/LoadBalancer → Core trong runbook.
- [x] Cập nhật IMPLEMENTATION, RUNBOOK, TEST_REPORT và tài liệu Monitoring.

Bằng chứng thực tế và các lần chạy lỗi/rerun nằm trong [TEST_REPORT](TEST_REPORT.md).
Các mục dưới đây chưa hoàn thành vì cần hệ thống/quyền/quyết định thật.

## Operator/Hiếu cần thực hiện trước deploy

- [ ] Review source fixes local và commit/push/PR theo policy nhóm; không tự đưa feature
  vào main trong phiên này. Hiếu kiểm bảng Settings cuối ở RUNBOOK mục 5, vẫn đúng hai
  Environments/role ARNs và ba repository switches. Không có Monitoring secret/variable mới.
- [ ] Chốt account, state có thẩm quyền, admin/provisioner, existing OIDC provider, quota
  và budget. Không apply state trống lên tài nguyên đã có ownership khác.
- [ ] Duyệt networking/API CIDRs cho runner và xác minh DNS/TCP443/TLS thật; không đổi
  CIDR từ source review. Chốt phí EKS 1.34 extended support hoặc review baseline upgrade riêng.
- [ ] Nếu từng dùng default Grafana cũ đã public, rotation qua phiên quản trị; source mới
  không xóa exposure lịch sử. Không gửi giá trị secrets vào repo/chat.
- [ ] Review/apply Core nếu cần và Add-ons với RBAC mới; provisioner bootstrap SM/AT/
  dashboard, kiểm CRDs/Service proxy/Grafana import. CI không tạo các prerequisites này.
- [ ] Kiểm hiệu lực OIDC tách role, main Environment restrictions và PR/feature denied.
  Chọn writer hợp lệ hoặc publish → reviewed manifest PR → deploy-existing.
- [ ] Bootstrap hai V1 images/manifests rồi deploy-existing; thu targets UP, metric labels,
  request series và smoke qua LB thật. Không bật CD trước Monitoring prerequisites.

## Minh và nhóm cần xác nhận bằng demo EKS

- [ ] Baseline V1 thực để xác nhận ngưỡng 95%; chưa có căn cứ sửa threshold/query hiện tại.
- [ ] V2: tải tốt liên tục, đo weights 10/30/60/100 theo revision, xem measurement và
  AnalysisRun trước mỗi manual promotion. Kiểm frontend active/preview/promote riêng.
- [ ] Kịch bản lỗi được duyệt: 100% 5xx canary, AnalysisRun Failed, controller abort về
  stable; reconcile Git image bằng PR. Abort không revert Git, CI không auto-undo.
- [ ] Kiểm mất scrape/no-data/no-traffic trên lab. Fallback template vẫn fail-open; nếu
  nhóm muốn controller fail-closed thì Minh/owner phải chốt policy bằng baseline rồi sửa
  template/tests trong thay đổi riêng. CI evidence không thay đổi chính sách controller.
- [ ] Xác nhận dữ liệu stable cũ trong window Service-scoped, duplicate scrape được khử
  trùng trong dashboard/traffic_split, và current-revision label có trên series thật.
- [ ] Thu bằng chứng E08/E09/E10, rollback frontend/backend và cleanup được duyệt.
- [ ] Thanh/owner xử lý frontend Jest test sau lọc Nature: expected 5 cards, actual 3
  với fixture/API local hiện có. Lần chạy đầy đủ được 6/7 pass; production build pass.
  Source app/test không đổi trong tích hợp, không sửa ngoài scope để làm xanh.

## Kết luận

Tích hợp source local được hoàn thiện và kiểm thử theo TEST_REPORT. Không có thay đổi
AWS/Settings hoặc kết luận E2E thành công. Các blocker trước deploy là operational
prerequisites và cloud acceptance nêu trên; frontend Jest còn lỗi dữ liệu/expectation
đã ghi nhận nên không tuyên bố toàn bộ regression xanh. Query fail-open là giới hạn ghi rõ,
không dùng CI xanh để tuyên bố controller giám sát an toàn khi mất dữ liệu.
