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
    assert client.post(url).status_code == 404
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
