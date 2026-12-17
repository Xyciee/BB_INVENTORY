import json
from django.conf import settings
from django.contrib.auth.hashers import make_password, check_password
from django.db import models


class Product(models.Model):
    CATEGORY_CHOICES = [
        ('lips', 'LIPS'),
        ('face', 'FACE'),
        ('eyes', 'EYES'),
        ('bath_and_body', 'BATH & BODY'),
        ('fragrance', 'FRAGRANCE'),
    ]

    barcode = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=200)
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, default='lips')
    variant = models.CharField(max_length=255, blank=True, default='')
    has_variants = models.BooleanField(default=True)
    image = models.FileField(upload_to='products/', blank=True, null=True)
    image_url = models.URLField(max_length=500, blank=True, default='')
    quantity = models.PositiveIntegerField(default=1)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discounted_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    is_archived = models.BooleanField(default=False, db_index=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    archived_by = models.CharField(max_length=150, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    @property
    def category_display(self):
        return self.get_category_display()

    @property
    def is_low_stock(self):
        return 0 < self.total_stock <= 5

    @property
    def selling_price(self):
        return self.discounted_price if self.discounted_price is not None else self.price

    @property
    def display_image(self):
        if self.image:
            return self.image.url
        return ''

    @property
    def total_stock(self):
        if self.has_variants:
            variants_qs = self.variants.all()
            if variants_qs.exists():
                return sum(v.stock for v in variants_qs)
        return self.quantity

    @property
    def variants_json(self):
        import json
        items = [
            {'id': v.id, 'name': v.name, 'seller_sku': v.seller_sku, 'stock': v.stock}
            for v in self.variants.all()
        ]
        if not items:
            items = [{'id': '', 'name': 'Standard', 'seller_sku': '', 'stock': self.quantity}]
        return json.dumps(items)

    def sync_variants(self):
        variants_qs = list(self.variants.all())
        if self.has_variants and variants_qs:
            self.quantity = sum(v.stock for v in variants_qs)
            self.variant = ', '.join(v.name for v in variants_qs)[:255]
        elif not self.has_variants:
            self.variant = 'Standard'
        else:
            self.variant = ''
        self.save(update_fields=['quantity', 'variant', 'updated_at'])

    def __str__(self):
        return f"{self.barcode} - {self.name}"


class ProductVariant(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='variants')
    name = models.CharField(max_length=150)
    seller_sku = models.CharField(max_length=100, blank=True, default='')
    description = models.TextField(blank=True, default='')
    stock = models.PositiveIntegerField(default=10)

    class Meta:
        ordering = ['product__name', 'id']

    def __str__(self):
        sku_str = f" [{self.seller_sku}]" if self.seller_sku else ""
        return f"{self.product.name} - {self.name}{sku_str} (Stock: {self.stock})"


class SalesOrder(models.Model):
    PAYMENT_CHOICES = [
        ('Cash', 'Cash'),
        ('GCash', 'GCash'),
        ('Maya', 'Maya'),
        ('Card', 'Credit/Debit Card'),
    ]

    order_number = models.CharField(max_length=50, unique=True)
    customer_name = models.CharField(max_length=150, default='Walk-in Customer', blank=True)
    payment_method = models.CharField(max_length=50, choices=PAYMENT_CHOICES, default='Cash')
    total_items = models.PositiveIntegerField(default=1)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    change_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.order_number} - {self.customer_name} (\u20B1{self.total_amount})"

    @property
    def items_list(self):
        return self.items.select_related('product').all()

    @property
    def items_json(self):
        data = []
        for itm in self.items.all():
            data.append({
                'name': itm.product.name if itm.product_id else 'Unknown Product',
                'variant': itm.variant_name or 'Standard',
                'qty': itm.quantity_sold,
                'price': float(itm.unit_price),
                'total': float(itm.total_amount),
            })
        return json.dumps(data)


class Sale(models.Model):
    order = models.ForeignKey(SalesOrder, on_delete=models.CASCADE, related_name='items', null=True, blank=True)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='sales')
    variant_name = models.CharField(max_length=150, blank=True, default='')
    quantity_sold = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    sold_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-sold_at']

    def __str__(self):
        return f"{self.product.name} ({self.variant_name}) x{self.quantity_sold}"


class StockAdjustment(models.Model):
    ADJUSTMENT_TYPE_CHOICES = [
        ('add', 'Stock In (+)'),
        ('deduct', 'Stock Out (-)'),
        ('set', 'Set Exact Count (=)'),
    ]

    REASON_CHOICES = [
        ('restock', 'Restock / Delivery'),
        ('damaged', 'Damaged / Expired'),
        ('returned', 'Customer Return'),
        ('audit', 'Physical Count / Audit'),
        ('lost', 'Lost / Shrinkage'),
        ('promo', 'Tester / Freebie'),
        ('other', 'Other'),
    ]

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='stock_adjustments')
    variant = models.ForeignKey(ProductVariant, on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_adjustments')
    variant_name = models.CharField(max_length=150, blank=True, default='Standard')
    adjustment_type = models.CharField(max_length=20, choices=ADJUSTMENT_TYPE_CHOICES, default='add')
    reason = models.CharField(max_length=30, choices=REASON_CHOICES, default='restock')
    previous_stock = models.PositiveIntegerField(default=0)
    quantity_change = models.IntegerField(default=0)
    new_stock = models.PositiveIntegerField(default=0)
    notes = models.TextField(blank=True, default='')
    adjusted_by = models.CharField(max_length=150, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        sign = '+' if self.quantity_change > 0 else ''
        return f"{self.product.name} ({self.variant_name}): {sign}{self.quantity_change} -> {self.new_stock}"


class ArchivedProduct(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='archive_records')
    barcode = models.CharField(max_length=100, blank=True, default='')
    name = models.CharField(max_length=200)
    category = models.CharField(max_length=50, default='lips')
    total_stock_at_archive = models.PositiveIntegerField(default=0)
    price_at_archive = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    variants_snapshot = models.TextField(blank=True, default='[]')
    archived_by = models.CharField(max_length=150, blank=True, default='')
    archived_at = models.DateTimeField(auto_now_add=True)
    restored_at = models.DateTimeField(null=True, blank=True)
    is_active_archive = models.BooleanField(default=True)

    class Meta:
        ordering = ['-archived_at']

    def __str__(self):
        status = 'Archived' if self.is_active_archive else 'Restored'
        return f"{self.name} ({self.barcode}) [{status}]"


class AuditLog(models.Model):
    MODULE_CHOICES = [
        ('AUTH', 'Authentication'),
        ('INVENTORY', 'Inventory'),
        ('VARIANTS', 'Product Variants'),
        ('STOCK', 'Stock Adjustment'),
        ('POS', 'POS / Checkout'),
        ('SALES', 'Transactions'),
        ('IMPORT_EXPORT', 'Import / Export'),
        ('UAC', 'User Access Control'),
    ]

    ACTION_CHOICES = [
        ('LOGIN', 'User Signed In'),
        ('LOGOUT', 'User Signed Out'),
        ('LOGIN_FAILED', 'Failed Sign-In'),
        ('PRODUCT_CREATE', 'Product Added'),
        ('PRODUCT_UPDATE', 'Product Updated'),
        ('PRODUCT_DELETE', 'Product Deleted'),
        ('VARIANT_CREATE', 'Variant Added'),
        ('VARIANT_UPDATE', 'Variant Updated'),
        ('VARIANT_DELETE', 'Variant Deleted'),
        ('VARIANT_TOGGLE', 'Variants Toggled'),
        ('STOCK_ADD', 'Stock Added'),
        ('STOCK_DEDUCT', 'Stock Deducted'),
        ('STOCK_SET', 'Stock Set'),
        ('SALE_CHECKOUT', 'POS Checkout'),
        ('ORDER_VOID', 'Order Voided'),
        ('INVENTORY_IMPORT', 'Excel/CSV Imported'),
        ('DATA_EXPORT', 'CSV Exported'),
        ('UAC_USER_CREATE', 'User Account Created'),
        ('UAC_PERMS_UPDATE', 'Permissions Updated'),
        ('UAC_USER_DELETE', 'User Account Deleted'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_logs',
    )
    username = models.CharField(max_length=150, default='system', db_index=True)
    module = models.CharField(max_length=40, choices=MODULE_CHOICES, default='INVENTORY', db_index=True)
    action = models.CharField(max_length=50, choices=ACTION_CHOICES, default='PRODUCT_UPDATE', db_index=True)
    target_name = models.CharField(max_length=255, blank=True, default='')
    target_code = models.CharField(max_length=100, blank=True, default='')
    quantity_change = models.IntegerField(null=True, blank=True)
    details = models.TextField(blank=True, default='')
    ip_address = models.CharField(max_length=64, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f"[{self.created_at:%Y-%m-%d %H:%M}] {self.username} - {self.get_action_display()}: {self.target_name}"


class UserAccessControl(models.Model):
    ROLE_CHOICES = [
        ('admin', 'Admin'),
        ('cashier', 'Cashier'),
    ]

    MODULE_FIELD_MAP = {
        'pos': 'can_access_pos',
        'inventory': 'can_access_inventory',
        'variants': 'can_access_variants',
        'stock_adjustment': 'can_access_stock_adjustment',
        'sales': 'can_access_sales',
        'analytics': 'can_access_analytics',
        'audit_logs': 'can_access_audit_logs',
    }

    MODULE_URL_ORDER = [
        ('pos', 'pos'),
        ('inventory', 'inventory'),
        ('variants', 'variants'),
        ('stock_adjustment', 'stock_adjustment'),
        ('sales', 'sales'),
        ('analytics', 'analytics_dashboard'),
        ('audit_logs', 'audit_logs'),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='uac',
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='cashier')
    can_access_pos = models.BooleanField(default=True)
    can_access_inventory = models.BooleanField(default=False)
    can_access_variants = models.BooleanField(default=False)
    can_access_stock_adjustment = models.BooleanField(default=False)
    can_access_sales = models.BooleanField(default=False)
    can_access_analytics = models.BooleanField(default=False)
    can_access_audit_logs = models.BooleanField(default=False)
    void_pin_hash = models.CharField(max_length=128, blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'User Access Control'
        verbose_name_plural = 'User Access Controls'

    @property
    def is_admin(self):
        return self.role == 'admin' or bool(self.user and self.user.is_superuser)

    @property
    def has_void_pin(self):
        return bool(self.void_pin_hash)

    def set_void_pin(self, raw_pin):
        self.void_pin_hash = make_password(str(raw_pin).strip())

    def check_void_pin(self, raw_pin):
        if not self.void_pin_hash or not raw_pin:
            return False
        return check_password(str(raw_pin).strip(), self.void_pin_hash)

    def has_module_access(self, module_key):
        if self.is_admin:
            return True
        field_name = self.MODULE_FIELD_MAP.get(module_key)
        if not field_name:
            return False
        return bool(getattr(self, field_name, False))

    def first_allowed_url_name(self):
        if self.is_admin:
            return 'pos'
        for mod_key, url_name in self.MODULE_URL_ORDER:
            if self.has_module_access(mod_key):
                return url_name
        return None

    def to_perms_dict(self):
        admin_flag = self.is_admin
        return {
            'is_admin': admin_flag,
            'role': 'admin' if admin_flag else 'cashier',
            'role_label': 'Admin' if admin_flag else 'Cashier',
            'pos': True if admin_flag else self.can_access_pos,
            'inventory': True if admin_flag else self.can_access_inventory,
            'variants': True if admin_flag else self.can_access_variants,
            'stock_adjustment': True if admin_flag else self.can_access_stock_adjustment,
            'sales': True if admin_flag else self.can_access_sales,
            'analytics': True if admin_flag else self.can_access_analytics,
            'audit_logs': True if admin_flag else self.can_access_audit_logs,
            'uac': admin_flag,
        }

    def __str__(self):
        return f"{self.user.username} ({self.get_role_display()})"


def get_or_create_uac(user):
    if not user or not user.is_authenticated:
        return None
    uac = getattr(user, 'uac', None)
    if uac is not None:
        return uac
    is_admin_user = bool(user.is_superuser or user.is_staff)
    uac, _ = UserAccessControl.objects.get_or_create(
        user=user,
        defaults={
            'role': 'admin' if is_admin_user else 'cashier',
            'can_access_pos': True,
            'can_access_inventory': is_admin_user,
            'can_access_variants': is_admin_user,
            'can_access_stock_adjustment': is_admin_user,
            'can_access_sales': is_admin_user,
            'can_access_analytics': is_admin_user,
            'can_access_audit_logs': is_admin_user,
        },
    )
    return uac
