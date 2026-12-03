# DA Ideas Vault: brief for idea collectors

Give this file to any person, chat or bot that collects ideas for us.

## Collect once

The full rules live in Notion: **Ideas Vault · Pipeline → 📏 Collection rules**. If they differ from this file, the Notion page wins.

- A post is collected **once**, in **🎞 Posts**, keyed by its shortcode (`instagram.com/reel/{shortcode}/`). That one time you save the link, the cover JPEG (`{shortcode}.jpg`), the caption, the handle, the posted date and the format. Check Posts first, and never collect a post that is already there.
- Metrics change, so they are read again **with a date**. Each read adds a row to **📈 Metric snapshots**, and the latest read is also copied onto the post.
- Ideas link to posts through **Example posts**. They never copy a post's numbers or cover.

## What we are building

Dream Aspect is building a free vault of **proven content ideas** for Instagram: reels and posts. The vault lives at dreamaspect.co/ideas.

- **Who uses it:**
  - Marketing decision-makers at brands, who are the main audience.
  - Creators, agencies and small brand owners.
- **What they get:** an idea they can make this week, proof that it worked, and a short line on why.
- **What we need from you:** ideas with evidence, in the format below.

## What counts as an idea

An idea is a **repeatable content move**, not one post. Another brand should be able to copy it.

- Good: "Hands-only unboxing, no face", "Guess the price on the street", "Founder answers the meanest comment".
- Bad: "Nike's Christmas ad" (one post), "Post more reels" (too vague).

## What counts as proven

- **Reels:** views at least **3×** the brand's median views. This is called "Breaking".
- **Carousels and photos:** views are not public, so use likes + comments at least 3× the brand's median.
- **Stronger proof:** the same idea worked for several brands. Count how many reels you checked, how many broke out, and across how many brands.
- **Ideas with no numbers:** for example from a newsletter, a podcast or Reddit, still send them. Mark the proof as `none`. We will check them later.

## Rules

1. Only use **public** numbers: views, likes, comments, reposts and forwards. Never claim watch time, saves, reach or retention.
2. Always give a link to the original post. Never download or re-upload the video.
3. Write in plain English. The title should be 6 words or fewer and say what you see in the post.
4. Don't invent numbers. If you don't know a value, leave it empty.
5. One idea per row. If two posts show the same idea, send it once and count both as evidence.

## Output format

Send **JSON lines**: one idea per line. You can also send a CSV with the same columns. Only `title` and `example_url` are required.

```json
{"title": "Hands-only unboxing, no face", "example_url": "https://www.instagram.com/reel/XXXX/", "post_type": "Reel", "brand": "@brandhandle", "posted": "2026-11-14", "views": 410000, "brand_median_views": 95000, "likes": 12000, "comments": 340, "reposts": 210, "forwards": 2300, "reels_sampled": 41, "reels_breaking": 26, "brands": 12, "industry": ["Jewelry & watches"], "topic": ["Product"], "format": "Product demo", "hook": "Visual hook", "goal": "Awareness", "why_it_worked": "The product never leaves the frame and the first touch of the box is the hook.", "insights": [{"text": "4.3× the brand's usual views", "type": "Reach", "evidence": "410K vs 95K median"}, {"text": "Worked for 12 brands", "type": "Cross-brand", "evidence": "26 of 41 reels broke out"}], "source_type": "Vetted account", "source_name": "@brandhandle", "found_by": "Bot"}
```

### Allowed values

Use only these values. If none fits, use `Other` or leave the field empty.

| Field | Values |
|---|---|
| post_type | Reel, Carousel, Photo, Story, Video post |
| industry | Jewelry & watches, Bags & accessories, Home decor & art, Furniture, Fashion & apparel, Eyewear, Consumer tech, Wellness, Beauty, Food & beverage, Real estate, Other |
| topic | Product, Founder story, Education, Humor, Customer, Process / craft, Launch, Culture |
| format | Talking head, Skit, UGC / testimonial, Tutorial / how-to, POV, Behind the scenes, Product demo, Trend / remix, Street interview, Before / after, Static / carousel |
| hook | Question, Contrarian, Result-first, Pattern break, Problem call-out, Curiosity gap, Visual hook, Number / list |
| goal | Awareness, Trust, Conversion, Retention, Community |
| insight type | Reach, Pass-along, Conversation, Consistency, Cross-brand, Efficiency, Recency, Craft |
| source_type | Vetted account, Newsletter, Reddit, Podcast, Client deck, Competitor analysis, Website |
| found_by | Bot, Human |

### Insights

An insight is a short, true line worth showing on the card. Write it in 6 words or fewer and back it with evidence.

Send every insight you find. We keep all of them and show the strongest one.

- Good: "6× usual views", "2.3K forwards", "Worked for 8 brands", "4× the comments", "Works with only a phone".
- Bad: "Watched to the end" (we can't see that), "Builds trust" (no evidence).

## Where to send it

Send the results in one of these ways:
- Paste the JSON lines in the chat with Claude.
- Forward the file to the Telegram bot.
- Drop the file into the Notion **📥 Drops** table.

Claude checks every idea, removes duplicates, tags it and adds it to the vault as Tagged. A person publishes it.
