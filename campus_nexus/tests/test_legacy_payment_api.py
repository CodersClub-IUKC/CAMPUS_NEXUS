from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from rest_framework.test import APITestCase

from campus_nexus.models import Association, AssociationAdmin, Charge, Dean, Fee, Guild, Member, Membership, Payment


class LegacyPaymentApiTests(APITestCase):
    """Legacy management API follows the existing PaymentAdmin privacy boundary."""

    @classmethod
    def setUpTestData(cls):
        users = get_user_model()
        cls.superuser = users.objects.create_superuser('legacy.root', 'root@example.com', 'StrongPass123!')
        cls.admin = users.objects.create_user('legacy.admin', is_staff=True)
        cls.other_admin = users.objects.create_user('legacy.other_admin', is_staff=True)
        cls.member_user = users.objects.create_user('legacy.member')
        cls.staff = users.objects.create_user('legacy.staff', is_staff=True)
        cls.dean = users.objects.create_user('legacy.dean', is_staff=True)
        cls.guild = users.objects.create_user('legacy.guild', is_staff=True)
        Dean.objects.create(user=cls.dean)
        Guild.objects.create(user=cls.guild)
        cls.association = Association.objects.create(name='Legacy A')
        cls.other_association = Association.objects.create(name='Legacy B')
        AssociationAdmin.objects.create(user=cls.admin, association=cls.association)
        AssociationAdmin.objects.create(user=cls.other_admin, association=cls.other_association)
        # Multiple-role users must retain the existing guild/dean privacy restriction.
        AssociationAdmin.objects.create(user=cls.dean, association=cls.association)
        cls.member = Member.objects.create(
            user=cls.member_user, first_name='Legacy', last_name='Member',
            email='legacy@example.com', phone='+256700123456', registration_number='LEG001', member_type='student',
        )
        cls.membership = Membership.objects.create(member=cls.member, association=cls.association)
        cls.other_membership = Membership.objects.create(member=cls.member, association=cls.other_association)
        cls.fee = Fee.objects.create(association=cls.association, fee_type='membership', amount=Decimal('100.00'))
        cls.other_fee = Fee.objects.create(association=cls.other_association, fee_type='membership', amount=Decimal('100.00'))
        cls.charge = Charge.objects.create(
            membership=cls.membership, association=cls.association, fee=cls.fee,
            amount_due=Decimal('100.00'), purpose='membership_fee',
        )
        cls.other_charge = Charge.objects.create(
            membership=cls.other_membership, association=cls.other_association,
            amount_due=Decimal('100.00'), purpose='membership_fee',
        )
        cls.payment = Payment.objects.create(membership=cls.membership, charge=cls.charge, amount_paid=Decimal('20.00'))
        cls.other_payment = Payment.objects.create(
            membership=cls.other_membership, charge=cls.other_charge, amount_paid=Decimal('20.00'),
        )

    def setUp(self):
        self.list_url = '/api/v2/campus_nexus/payments/'
        self.detail_url = f'{self.list_url}{self.payment.pk}/'
        self.foreign_url = f'{self.list_url}{self.other_payment.pk}/'

    def test_anonymous_and_non_management_roles_are_rejected(self):
        self.assertEqual(self.client.get(self.list_url).status_code, 401)
        for user in (self.member_user, self.staff, self.dean, self.guild):
            self.client.force_authenticate(user)
            for method, url in (('get', self.list_url), ('get', self.detail_url),
                                ('post', self.list_url), ('patch', self.detail_url), ('delete', self.detail_url)):
                with self.subTest(user=user.username, method=method):
                    response = getattr(self.client, method)(url)
                    self.assertEqual(response.status_code, 403)

    def test_association_admin_list_and_detail_are_scoped(self):
        self.client.force_authenticate(self.admin)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item['id'] for item in response.data], [self.payment.pk])
        self.assertEqual(self.client.get(self.detail_url).status_code, 200)
        for method in ('get', 'patch', 'put', 'delete'):
            with self.subTest(method=method):
                self.assertEqual(getattr(self.client, method)(self.foreign_url).status_code, 404)

    def test_superuser_can_read_all_associations(self):
        self.client.force_authenticate(self.superuser)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual({item['id'] for item in response.data}, {self.payment.pk, self.other_payment.pk})
        self.assertEqual(self.client.get(self.foreign_url).status_code, 200)

    def test_related_record_injection_is_rejected_for_create_and_update(self):
        self.client.force_authenticate(self.admin)
        for field, value in (('membership', self.other_membership.pk),
                             ('charge', self.other_charge.pk), ('fee', self.other_fee.pk)):
            with self.subTest(field=field):
                data = {'membership': self.membership.pk, 'charge': self.charge.pk, 'amount_paid': '10.00', field: value}
                self.assertEqual(self.client.post(self.list_url, data).status_code, 400)
                self.assertEqual(self.client.patch(self.detail_url, {field: value}).status_code, 400)
        self.assertEqual(Payment.objects.count(), 2)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.membership_id, self.membership.pk)
        self.assertEqual(self.payment.charge_id, self.charge.pk)

    def test_valid_local_payment_recording_and_update_still_work(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(self.list_url, {
            'membership': self.membership.pk, 'charge': self.charge.pk, 'amount_paid': '10.00',
            'recorded_by': self.other_admin.pk,
        })
        self.assertEqual(response.status_code, 201, response.data)
        payment = Payment.objects.get(pk=response.data['id'])
        self.assertEqual(payment.recorded_by_id, self.admin.pk)
        self.assertTrue(payment.reference_code.startswith('PAY-'))
        url = f'{self.list_url}{payment.pk}/'
        response = self.client.patch(url, {'note': 'Verified', 'recorded_by': self.other_admin.pk})
        self.assertEqual(response.status_code, 200, response.data)
        payment.refresh_from_db()
        self.assertEqual(payment.recorded_by_id, self.admin.pk)
        self.assertEqual(payment.note, 'Verified')

    def test_model_integrity_checks_apply_to_legacy_writes(self):
        self.client.force_authenticate(self.superuser)
        cases = (
            {'amount_paid': '0.00'}, {'amount_paid': '999.00'},
            {'membership': self.other_membership.pk},
            {'fee': self.other_fee.pk}, {'reference_code': self.other_payment.reference_code},
        )
        for changes in cases:
            with self.subTest(changes=changes):
                data = {'membership': self.membership.pk, 'charge': self.charge.pk, 'amount_paid': '10.00'}
                data.update(changes)
                self.assertEqual(self.client.post(self.list_url, data).status_code, 400)
        response = self.client.patch(self.detail_url, {'reference_code': 'CHANGED'})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Payment.objects.count(), 2)

    def test_authorization_denials_leave_payments_unchanged(self):
        self.client.force_authenticate(self.admin)
        before = list(Payment.objects.order_by('pk').values())
        mail.outbox.clear()
        self.assertEqual(self.client.delete(self.foreign_url).status_code, 404)
        self.assertEqual(self.client.patch(self.foreign_url, {'amount_paid': '1.00'}).status_code, 404)
        self.assertEqual(before, list(Payment.objects.order_by('pk').values()))
        self.assertEqual(mail.outbox, [])
