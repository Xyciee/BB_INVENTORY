import json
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
