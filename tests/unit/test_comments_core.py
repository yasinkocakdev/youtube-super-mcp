import pytest

from youtube_super_mcp.core.comments import looks_like_question


@pytest.mark.parametrize(
    "text",
    [
        "Does this work on Windows?",
        "what a great video",
        "How do you set this up",
        "Why is the sky blue",
        "Can you make a part 2",
        "Could someone explain the second step",
        "Is it free",
        "Should I use the older version",
        "  ...Which one is better",
        "WHEN is the next video",
        "Nasıl yapıyorsun bunu",
        "NEDEN böyle oldu",
        "Niçin kapattın",
        "Kim bu adam",
        "Nerede bulabilirim",
        "Ne zaman çıkacak",
        "Hangi programı kullanıyorsun",
        "Kaç para tuttu",
        "İyi mi oldu bence",
        "Bunu biliyor musun",
        "Sen de geliyor musun bize",
        "Burada mısın",
        "Ben mi yanlış yaptım",
        "Bu iş olur mu",
        "Güzel mü sence",
        "Nerdeyim ben, anlamadım ki?",
        "هل يعمل هذا؟",
    ],
)
def test_positive(text):
    assert looks_like_question(text)


@pytest.mark.parametrize(
    "text",
    [
        "Great video, thanks",
        "Kimse bilmiyor bunu",
        "Mısır çok güzel",
        "Muhteşem bir anlatım",
        "I love this channel",
        "Whatever you say",
        "Dozens of people agree",
        "Kimya dersi gibi",
        "Nehir kenarında çekilmiş",
        "Mimar olmak istiyorum",
        "",
        "   ",
    ],
)
def test_negative(text):
    assert not looks_like_question(text)
