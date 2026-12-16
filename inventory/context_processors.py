from .models import ProductVariant


def variants_processor(request):
    try:
        variant_names = list(
            ProductVariant.objects.values_list('name', flat=True)
            .distinct()
            .order_by('name')
        )
    except Exception:
        variant_names = []

    return {
        'all_variant_names': variant_names,
    }
