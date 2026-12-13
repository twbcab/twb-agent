"""TWB Travel Planner daily post agent: writes a post and publishes it through Buffer."""
import datetime
import json
import os
import pathlib
import sys
import urllib.parse
import urllib.request

FOOTER = ("\n\n📞 WhatsApp/Call: 9608366813\n🌐 https://twbcab.com\n"
          "#TWBTravelPlanner #PatnaTaxi #BiharTourism #CabService")

# (topic, backup caption used when AI writing is unavailable)
TOPICS = [
    ("Patna to Nalanda taxi", "Itihaas ko kareeb se dekhiye 🏛️ Patna se Nalanda, AC cab driver ke saath."),
    ("Patna to Rajgir trip", "Rajgir ki pahadiyan aur Vishwa Shanti Stupa ⛰️ Apna trip plan kijiye."),
    ("Patna airport pickup and drop", "Subah ki flight ho ya raat ki ✈️ Airport cab pehle se book kijiye."),
    ("Patna to Bodh Gaya", "Mahabodhi Mandir ke darshan 🙏 Parivaar ke saath aaram se chaliye."),
    ("Patna to Vaishali", "Kahin paas ghoomne ka mann hai? 🚗 Patna se Vaishali chaliye."),
    ("Wedding cars and guest transport", "Shaadi ke liye gaadi 💐 Pehle se baat kar lijiye."),
    ("Tirth yatra by cab: Varanasi, Ayodhya, Deoghar", "Tirth yatra ka plan? 🛕 Tareekh bataiye, route hum banayenge."),
    ("Tempo Traveller for groups", "Bada group, ek gaadi 🚐 Tempo Traveller ke liye sampark kijiye."),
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


def write_caption(topic, backup):
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        return backup
    prompt = (f"Write a fresh Hinglish (Roman script) social media caption for TWB Travel Planner, "
              f"a Patna taxi and tour service. Topic: {topic}. Date: {TODAY}. 2-3 short lines with 1-2 emojis. "
              "Do not mention prices, discounts, ratings, guarantees, phone numbers, links or hashtags. "
              "Do not invent facts. Return only the caption.")
    model = os.getenv("GEMINI_MODEL") or "gemini-flash-latest"
    try:
        data = post_json(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                         {"contents": [{"parts": [{"text": prompt}]}]}, {"x-goog-api-key": key})
        return data["candidates"][0]["content"]["parts"][0]["text"].strip() or backup
    except Exception as error:
        print("AI caption failed, using backup:", error)
        return backup


def pick_media(folder, extensions):
    directory = ROOT / folder
    files = sorted(f for f in directory.glob("*") if f.suffix.lower() in extensions)
    if not files:
        return None
    chosen = files[TODAY.toordinal() % len(files)]
    repo, sha = os.getenv("GITHUB_REPOSITORY"), os.getenv("GITHUB_SHA")
    return f"https://cdn.jsdelivr.net/gh/{repo}@{sha}/{folder}/{urllib.parse.quote(chosen.name)}"


def buffer(query, variables=None):
    data = post_json("https://api.buffer.com", {"query": query, "variables": variables or {}},
                     {"Authorization": "Bearer " + os.environ["BUFFER_API_KEY"]})
    if data.get("errors"):
        raise RuntimeError(data["errors"])
    return data["data"]


def main():
    topic, backup = TOPICS[TODAY.toordinal() % len(TOPICS)]
    text = write_caption(topic, backup) + FOOTER
    photo = pick_media("photos", {".jpg", ".jpeg", ".png"})
    video = pick_media("videos", {".mp4"})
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
                meta = {"youtube": {"title": f"{topic} | TWB Travel Planner"[:100], "categoryId": "19"}}
            else:
                continue
            if not media:
                print(service, "skipped: folder mein media nahi hai")
                continue
            payload = {"channelId": channel["id"], "text": text, "schedulingType": "automatic",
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
