import pytest
from django.contrib.auth.models import User
from .views import seed

pytestmark = pytest.mark.django_db


@pytest.fixture
def hero(client):
    u = User.objects.create_user("hero")
    seed(u)
    client.force_login(u)
    return u


def test_login_required(client):
    assert client.get("/").url.startswith("/login/")


def test_reward_once(client, hero):
    quest = hero.quest_set.get(name="Создать модель квеста")
    branch = hero.skill_set.get(name="Django ORM")
    assert not branch.unlocked
    url = f"/finish/{quest.pk}/"
    assert client.get(url).status_code == 405
    assert client.post(url).status_code == 302
    second = client.post(url, follow=True)
    assert second.status_code == 200
    assert "Этот квест уже выполнен" in second.content.decode()
    assert second.context["xp"] == 200
    assert hero.boss_set.get().left == 100
    assert branch.unlocked
    page = client.get("/?page=skills")
    assert page.context["xp"] == 200 and page.context["level"] == 3
    assert "Закрыто" not in page.content.decode()


def test_other_player(client, hero):
    q = hero.quest_set.filter(done=None).first()
    client.force_login(User.objects.create_user("guest"))
    assert client.post(f"/finish/{q.pk}/").status_code == 404
    assert client.get(f"/quest/{q.pk}/").status_code == 404
    client.post(f"/delete/{q.pk}/")
    assert hero.quest_set.filter(pk=q.pk).exists()
    assert (
        client.post("/quest/", dict(name="Test", reward=50, skill=q.skill_id))
        .context["form"]
        .errors
    )


def test_locked(client, hero):
    skill = hero.skill_set.get(name="Django ORM")
    assert (
        client.post("/quest/", dict(name="Test", reward=50, skill=skill.pk))
        .context["form"]
        .errors
    )


def test_crud(client, hero):
    data = dict(name="Test", reward=50, skill=hero.skill_set.first().pk)
    client.post("/quest/", data)
    q = hero.quest_set.get(name="Test")
    data["reward"] = 100
    client.post(f"/quest/{q.pk}/", data)
    q.refresh_from_db()
    assert q.reward == 100
    client.post(f"/delete/{q.pk}/")
    assert not hero.quest_set.filter(pk=q.pk).exists()


def test_victory(client, hero):
    for q in hero.quest_set.filter(done=None):
        client.post(f"/finish/{q.pk}/")
    assert hero.boss_set.get().left == 0
    assert "Победа!" in client.get("/").content.decode()


@pytest.mark.parametrize("kind,values", [("boss", dict(hp=100)), ("skill", {})])
def test_management(client, hero, kind, values):
    records = getattr(hero, kind + "_set")
    client.post(f"/{kind}/", dict(name="Demo", **values))
    obj = records.get(name="Demo")
    url = f"/{kind}/{obj.pk}/"
    assert client.get(url).status_code == 200
    client.post(url, dict(name="New", **values))
    obj.refresh_from_db()
    assert obj.name == "New"
    client.post(url + "delete/")
    assert not records.filter(pk=obj.pk).exists()


@pytest.mark.parametrize("kind", ["skill", "boss"])
def test_protected(client, hero, kind):
    obj = getattr(hero, kind + "_set").first()
    url = f"/{kind}/{obj.pk}/"
    client.post(url + "delete/")
    obj.refresh_from_db()
    client.force_login(User.objects.create_user("other"))
    assert client.post(url, dict(name="evil")).status_code == 404
    client.post(url + "delete/")
    obj.refresh_from_db()
    assert obj.name != "evil"


def test_history(client, hero):
    q = hero.quest_set.filter(done__isnull=False).first()
    assert client.get(f"/quest/{q.pk}/").status_code == 404
    client.post(f"/quest/{q.pk}/delete/")
    q.refresh_from_db()
    assert q.done


def test_preserve_progress(client, hero):
    skill = hero.skill_set.first()
    client.post(f"/skill/{skill.pk}/", {"name": "Основы", "parent": skill.pk})
    skill.refresh_from_db()
    assert skill.parent_id is None and skill.name == "Основы"
    boss = hero.boss_set.get()
    client.post(f"/boss/{boss.pk}/", {"name": "Зачёт", "hp": 1000})
    boss.refresh_from_db()
    assert boss.hp == 200 and boss.name == "Зачёт"


def test_pages(client, hero):
    assert "Мои квесты" in client.get("/").content.decode()
    assert "Закрыто" in client.get("/?page=skills").content.decode()
    assert "Первый шаг" in client.get("/?page=stats").content.decode()


def test_first_quest(client):
    user = User.objects.create_user("new")
    client.force_login(user)
    assert client.get("/quest/").url == "/skill/?next=quest"
    response = client.post("/skill/?next=quest", {"name": "Python"})
    skill = user.skill_set.get()
    assert response.url == f"/quest/?skill={skill.pk}"
    form = client.get(response.url).context["form"]
    assert str(form["skill"].value()) == str(skill.pk)
    assert form["reward"].value() == 50


def test_skill_points(client, hero):
    before = client.get("/?page=skills").content.decode()
    assert "Ещё 50 XP в «Django»" in before
    q = hero.quest_set.get(name="Создать модель квеста")
    client.post(f"/finish/{q.pk}/")
    page = client.get("/?page=skills")
    django = page.context["skills"][0].children[0]
    assert django.total == 100 and django.level == 2
    assert django.children[0].remaining == 0


def test_stats_dates(client, hero):
    from django.utils import timezone
    from datetime import timedelta

    hero.quest_set.filter(name="Написать функцию").update(
        done=timezone.now() - timedelta(days=10)
    )
    page = client.get("/?page=stats")
    assert page.context["xp"] == 150
    assert page.context["weekly"] == 100
    assert page.context["badges"][0][2] == timezone.localdate() - timedelta(days=10)
    assert not page.context["badges"][2][2]
    for q in hero.quest_set.filter(done=None):
        client.post(f"/finish/{q.pk}/")
    page = client.get("/?page=stats")
    assert page.context["weekly"] == 250
    assert page.context["badges"][2][2] == timezone.localdate()


def test_no_empty_blocks(client):
    user = User.objects.create_user("blank")
    client.force_login(user)
    assert "История квестов" not in client.get("/").content.decode()
    assert 'class="chart"' not in client.get("/?page=stats").content.decode()


def test_account_validation(client):
    data = dict(username="novice", password1="123", password2="123")
    page = client.post("/signup/", data)
    assert page.context["form"].errors
    assert not User.objects.filter(username="novice").exists()


def test_skill_queries(client, hero, django_assert_num_queries):
    for i in range(15):
        hero.skill_set.create(name=f"Навык {i}")
    with django_assert_num_queries(4):
        page = client.get("/?page=skills")
    assert "Навык 14" in page.content.decode()


def test_boss_link_with_one_skill(client):
    user = User.objects.create_user("player")
    skill = user.skill_set.create(name="Французский")
    boss = user.boss_set.create(name="Экзамен", hp=200)
    client.force_login(user)
    form = client.get(f"/quest/?boss={boss.pk}").context["form"]
    assert form["skill"].value() == skill.pk
    assert int(form["boss"].value()) == boss.pk
    assert (
        client.post(
            "/quest/", dict(name="Перевод", skill=skill.pk, reward=50, boss=boss.pk)
        ).status_code
        == 302
    )
    assert boss.quests.get().skill == skill
