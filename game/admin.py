from django.contrib import admin
from .models import Skill, Boss, Quest


@admin.register(Skill, Boss, Quest)
class ProgressAdmin(admin.ModelAdmin):
    list_display = ("name", "owner")
    search_fields = ("name", "owner__username")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
