from django.db import models
from django.contrib.auth.models import User
from django.db.models import Sum


class Owned(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    name = models.CharField("Название", max_length=80)

    class Meta:
        abstract = True

    def __str__(self):
        return self.name


class Skill(Owned):
    parent = models.ForeignKey(
        "self",
        verbose_name="Предыдущий навык",
        blank=True,
        null=True,
        on_delete=models.PROTECT,
        related_name="branches",
    )

    @property
    def xp(self):
        return (
            self.quests.filter(done__isnull=False).aggregate(total=Sum("reward"))[
                "total"
            ]
            or 0
        )

    @property
    def unlocked(self):
        return not self.parent_id or self.parent.xp >= 100


class Boss(Owned):
    hp = models.PositiveIntegerField(
        "Здоровье", choices=[(n, str(n)) for n in (100, 200, 500, 1000)]
    )

    @property
    def left(self):
        damage = (
            self.quests.filter(done__isnull=False).aggregate(total=Sum("reward"))[
                "total"
            ]
            or 0
        )
        return max(0, self.hp - damage)


class Quest(Owned):
    skill = models.ForeignKey(
        Skill, verbose_name="Навык", on_delete=models.PROTECT, related_name="quests"
    )
    boss = models.ForeignKey(
        Boss,
        verbose_name="Босс (необязательно)",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="quests",
    )
    reward = models.PositiveIntegerField(
        "Награда", choices=[(n, f"{n} XP") for n in (25, 50, 75, 100)]
    )
    done = models.DateTimeField(null=True, editable=False)
