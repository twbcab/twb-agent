"""TWB Travel Planner daily post agent: writes a post and publishes it through Buffer."""
import datetime
import json
import os
import pathlib
import re
import sys
import unicodedata
import urllib.parse
import urllib.request

CONTACT = "\n\n📞 WhatsApp/Call: 9608366813\n🌐 https://twbcab.com"

# Website ke hisaab se jagah aur sewaen. Naya naam jodna ho to isi list mein likhiye.
TOPICS = [
    "Nalanda", "Rajgir", "Pawapuri", "Bodh Gaya", "Gaya", "Patna", "Vaishali", "Sitamarhi", "Sasaram",
    "Deoghar", "Ranchi", "Varanasi", "Ayodhya", "Prayagraj", "New Delhi", "Jaipur", "Haridwar", "Rishikesh",
    "Char Dham Yatra", "Nepal Pashupatinath", "Patna Airport Taxi", "Gaya Airport Pickup",
    "Patna Junction Railway Station Taxi", "Outstation Cab from Patna", "Local Sightseeing Cab",
    "Tour Packages", "Wedding Car", "Tempo Traveller for Groups", "Trip Planner",
    # Poore India ke mashhoor tourist places (custom holiday planning)
    "Agra Taj Mahal", "Mathura Vrindavan", "Lucknow", "Shimla", "Manali", "Dharamshala", "Srinagar Kashmir",
    "Leh Ladakh", "Amritsar Golden Temple", "Udaipur", "Jodhpur", "Jaisalmer", "Ajmer Pushkar", "Nainital",
    "Mussoorie", "Goa", "Mumbai", "Shirdi", "Ajanta Ellora", "Dwarka", "Somnath", "Gir National Park",
    "Ujjain Mahakaleshwar", "Khajuraho", "Kolkata", "Darjeeling", "Gangtok Sikkim", "Puri Jagannath",
    "Konark Sun Temple", "Shillong", "Kaziranga", "Hyderabad", "Tirupati", "Mysuru", "Hampi", "Ooty",
    "Munnar Kerala", "Alleppey Backwaters", "Kanyakumari", "Rameswaram", "Madurai", "Andaman",
]

SERVICES = [
    "✈️ Patna airport pickup aur drop ke liye cab book kijiye.",
    "🚉 Railway station pickup aur drop ke liye cab book kijiye.",
    "🚗 Outstation aur local cab, driver ke saath.",
    "🗺️ Apna trip plan banwaiye: route, gaadi aur din ke hisaab se.",
]

ROOT = pathlib.Path(__file__).parent
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30))).date()
DRY_RUN = os.getenv("DRY_RUN") == "true"


def post_json(url, body, headers):
    request = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "twb-agent", **headers})
    with urllib.request.urlopen(request, timeout=90) as response:
        return json.load(response)


def hashtag(word):
    return "#" + "".join(c for c in str(word) if unicodedata.category(c)[0] in "LMN")


def write_content(topic):
    content = {"title": f"{topic} Cab Booking | TWB Travel Planner",
               "description": f"{topic} ke liye cab aur travel planning. Apni tareekh aur yatriyon ki sankhya bataiye.",
               "hashtags": [topic, "PatnaTaxi", "CabBooking"]}
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        return content
    prompt = (f"You write social posts for TWB Travel Planner, a Patna cab, tour and trip planning service. "
              f"Topic: {topic}. Date: {TODAY}. Return JSON with keys title (under 70 characters), "
              "description (2-3 short Hinglish lines in Roman script with 1-2 emojis) and hashtags "
              "(array of 4 relevant hashtags). We book cabs only, not flight or train tickets. "
              "No prices, discounts, ratings, guarantees, phone numbers or links. Do not invent facts.")
    model = os.getenv("GEMINI_MODEL") or "gemini-flash-latest"
    try:
        data = post_json(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                         {"contents": [{"parts": [{"text": prompt}]}],
                          "generationConfig": {"responseMimeType": "application/json"}},
                         {"x-goog-api-key": key})
        result = json.loads(data["candidates"][0]["content"]["parts"][0]["text"])
        content.update({k: result[k] for k in content if result.get(k)})
    except Exception as error:
        print("AI content failed, using backup:", error)
    return content


def pick_media(folder, extensions):
    # folder ke andar ya repository mein seedhe daali gayi files, dono chalti hain
    files = sorted(f for directory in (ROOT / folder, ROOT) for f in directory.glob("*")
                   if f.suffix.lower() in extensions)
    if not files:
        return None, None
    chosen = files[TODAY.toordinal() % len(files)]
    repo, sha = os.getenv("GITHUB_REPOSITORY"), os.getenv("GITHUB_SHA")
    path = urllib.parse.quote(chosen.relative_to(ROOT).as_posix())
    return f"https://cdn.jsdelivr.net/gh/{repo}@{sha}/{path}", chosen.stem


def make_post(name):
    # file ka naam hi topic hai; camera jaise naam (IMG_1234) par upar wali list chalegi
    if not name or re.match(r"(?i)(img|dsc|vid|pxl|mov|whatsapp|screenshot|[0-9])", name):
        name = TOPICS[TODAY.toordinal() % len(TOPICS)]
    content = write_content(name)
    # Instagram ek post mein 5 se zyada hashtag nahi leta
    tags = list(dict.fromkeys(["#TWBTravelPlanner"] + [hashtag(t) for t in content["hashtags"]]))
    tags = [t for t in tags if len(t) > 1][:5]
    text = (f"{content['title']}\n\n{content['description']}\n{SERVICES[TODAY.toordinal() % len(SERVICES)]}"
            f"{CONTACT}\n{' '.join(tags)}")
    return content["title"][:100], text


def buffer(query, variables=None):
    data = post_json("https://api.buffer.com", {"query": query, "variables": variables or {}},
                     {"Authorization": "Bearer " + os.environ["BUFFER_API_KEY"]})
    if data.get("errors"):
        raise RuntimeError(data["errors"])
    return data["data"]


def main():
    photo, photo_name = pick_media("photos", {".jpg", ".jpeg", ".png"})
    video, video_name = pick_media("videos", {".mp4"})
    title, text = make_post(photo_name)
    video_title, video_text = make_post(video_name) if video else (title, text)
    print(text, "\nPhoto:", photo, "\nVideo:", video)
    if DRY_RUN:
        return
    failed = []
    for org in buffer("query { account { organizations { id } } }")["account"]["organizations"]:
        channels = buffer("query($id: OrganizationId!) { channels(input: {organizationId: $id}) { id service } }",
                          {"id": org["id"]})["channels"]
        for channel in channels:
            service = channel["service"]
            if service == "facebook":
                media, kind, meta = photo, "image", {"facebook": {"type": "post"}}
            elif service == "instagram":
                media, kind, meta = photo, "image", {"instagram": {"type": "post", "shouldShareToFeed": True}}
            elif service == "youtube":
                media, kind = video, "video"
                meta = {"youtube": {"title": video_title, "categoryId": "19"}}
            else:
                continue
            if not media:
                print(service, "skipped: folder mein media nahi hai")
                continue
            payload = {"channelId": channel["id"], "text": video_text if service == "youtube" else text,
                       "schedulingType": "automatic",
                       "mode": "shareNow", "assets": [{kind: {"url": media}}], "metadata": meta}
            try:
                result = buffer(
                    "mutation($input: CreatePostInput!) { createPost(input: $input) { "
                    "... on PostActionSuccess { post { id } } ... on MutationError { message } } }",
                    {"input": payload})["createPost"]
                if "post" not in result:
                    raise RuntimeError(result.get("message"))
                print(service, "OK")
            except Exception as error:
                print(service, "FAILED:", error)
                failed.append(service)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
