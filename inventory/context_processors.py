from .models import ProductVariant, get_or_create_uac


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


def uac_processor(request):
    default_perms = {
        'is_admin': False,
        'role': 'cashier',
        'role_label': 'Cashier',
        'pos': False,
        'inventory': False,
        'variants': False,
        'stock_adjustment': False,
        'sales': False,
        'analytics': False,
        'audit_logs': False,
        'uac': False,
    }
    try:
        user = getattr(request, 'user', None)
        if user and user.is_authenticated:
            uac = get_or_create_uac(user)
            if uac:
                return {
                    'uac_profile': uac,
                    'uac_perms': uac.to_perms_dict(),
                    'uac_home_url': uac.first_allowed_url_name() or 'no_access',
                }
    except Exception:
        pass

    return {
        'uac_profile': None,
        'uac_perms': default_perms,
        'uac_home_url': 'login',
    }
