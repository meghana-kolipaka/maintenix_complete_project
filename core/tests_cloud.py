"""Tests for the cloud features: DynamoDB audit trail and S3 storage settings.

AWS is never called: boto3 is mocked, so these run anywhere (including CI).
"""
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from . import audit
from .models import MaintenanceRequest
from .tests import make_user


class AuditBackendTests(TestCase):
    def setUp(self):
        self.reporter = make_user("rep", "reporter")
        self.req = MaintenanceRequest.objects.create(
            title="Broken light", location="Hall", description="Flickers", reported_by=self.reporter)

    def test_default_backend_does_nothing(self):
        with mock.patch.object(audit, "_table") as table:
            self.assertFalse(audit.record_event(self.req, "created", actor=self.reporter))
        table.assert_not_called()

    @override_settings(AUDIT_BACKEND="dynamodb")
    def test_dynamodb_backend_writes_expected_item(self):
        table = mock.Mock()
        with mock.patch.object(audit, "_table", return_value=table):
            ok = audit.record_event(self.req, "status_changed", actor=self.reporter,
                                    from_status="pending", to_status="assigned")
        self.assertTrue(ok)
        item = table.put_item.call_args.kwargs["Item"]
        self.assertEqual(item["entity"], f"REQUEST#{self.req.pk}")
        self.assertEqual(item["event_type"], "status_changed")
        self.assertEqual((item["from_status"], item["to_status"]), ("pending", "assigned"))
        self.assertEqual(item["actor"], "rep")

    @override_settings(AUDIT_BACKEND="dynamodb")
    def test_audit_failure_never_breaks_the_request(self):
        table = mock.Mock()
        table.put_item.side_effect = RuntimeError("AWS unavailable")
        with mock.patch.object(audit, "_table", return_value=table):
            with self.assertLogs("core.audit", level="ERROR"):
                self.assertFalse(audit.record_event(self.req, "created", actor=self.reporter))


class AuditHookTests(TestCase):
    def setUp(self):
        self.reporter = make_user("rep", "reporter")
        self.tech = make_user("tech", "technician")
        self.manager = make_user("mgr", "manager")

    def test_reporting_an_issue_records_created_event(self):
        self.client.force_login(self.reporter)
        with mock.patch("core.views.audit.record_event") as rec:
            self.client.post(reverse("report_issue"), {
                "title": "Leak", "location": "Block B", "description": "Tap", "priority": "high"})
        self.assertEqual(rec.call_args.args[1], "created")

    def test_assigning_records_assigned_event(self):
        req = MaintenanceRequest.objects.create(
            title="Leak", location="A", description="x", reported_by=self.reporter)
        self.client.force_login(self.manager)
        with mock.patch("core.views.audit.record_event") as rec:
            self.client.post(reverse("assign_request", args=[req.pk]), {"assigned_to": self.tech.pk})
        self.assertEqual(rec.call_args.args[1], "assigned")
        self.assertEqual(rec.call_args.kwargs["from_status"], "pending")

    def test_status_change_records_event_with_old_and_new_status(self):
        req = MaintenanceRequest.objects.create(
            title="Leak", location="A", description="x", reported_by=self.reporter,
            assigned_to=self.tech, status="assigned")
        self.client.force_login(self.tech)
        with mock.patch("core.views.audit.record_event") as rec:
            self.client.post(reverse("update_request_status", args=[req.pk]), {"status": "in_progress"})
        self.assertEqual(rec.call_args.args[1], "status_changed")
        self.assertEqual(rec.call_args.kwargs["from_status"], "assigned")
        self.assertEqual(rec.call_args.kwargs["to_status"], "in_progress")
