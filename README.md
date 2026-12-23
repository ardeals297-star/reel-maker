# Reel Maker

Bas ek prompt likho, aur GitHub ek short 2D ya typography reel (MP4) bana kar link de dega.
Koi AI nahi, koi paid key nahi. Jo words aap likhoge, unhi ko animate kiya jaata hai.

## 3 steps (phone se bhi)

1. Is repo ko kholo aur **Actions** tab par jao.
2. Left side se **Reel Maker** chuno, phir **Run workflow** dabao.
3. **prompt** box mein apni scenes likho (| se alag karke), style, theme aur shape chuno, phir **Run workflow** dabao.

Kuch minute baad same run ke page par video ka link milega. Ya **Releases** mein `reel-...` wali entry kholo.

Doosra tarika (sabse aasan): ye link kholo, **https://github.com/ardeals297-star/reel-maker/issues/new?template=reel.yml**. Prompt box mein scenes likho (`|` se alag), **Submit new issue** dabao. 2-3 minute baad usi issue par comment mein video ka link aayega.

Issue form mein sirf prompt hai. Style, theme aur shape ke liye issue ke prompt ke sabse upar `style:`, `theme:`, `ratio:` ki line likh sakte ho (neeche example dekho). Blank issues band hain, isliye form wala hi tarika chalega.

## Prompt format

Scenes ko `|` se alag karo (ya naye line mein likho).

Typography (sirf bade words, animated):
```
Mehnat karo | Sabr rakho | Success tumhari hai
```

2D (scene ke keywords se drawing bante hain):
```
Subah ka suraj | Shehar mein barish | Masjid mein sukoon | Dil se pyaar karo
```

Issue ke andar aise likho:
```
style: 2d
theme: neon
ratio: 16:9

Raat ko chand nikla
Pahad ke peeche suraj
Phool khilte hain
```

## Styles, themes, shapes

- **style**: `typography` (kinetic text), `2d` (flat scenes + text), `both-mixed` (ek typography, ek 2d, baari baari), `explainer` (dark-gold explainer: hook, mistakes, checklist, brand card; neeche dekho).
- **theme**: `dark-gold`, `neon`, `pastel`, `mono`, `sunrise`.
- **ratio**: `9:16` (reels/shorts, default), `1:1`, `16:9`.

2D scenes ke keywords (Hindi, Hinglish, English dono chalte hain): suraj/sun, chand/raat/moon, tare/stars, baadal/cloud, barish/rain, pahad/mountain, ped/tree, paani/nadi/sea, dil/pyaar/heart, shehar/city, masjid/eid/mosque, phool/flower. Kuch match na ho to ek default countryside scene banta hai.

Har scene lagbhag 2.5 se 3.5 second ka hota hai (words ke hisaab se). Maximum 12 scenes.

## Explainer style (hook, mistake, checklist, brand)

Ye style apne aap chalti hai jab prompt mein `hook:` ya `mistake:` wali line ho. Issue form mein bas paste karke **Submit new issue** dabao. Ye hamesha 9:16 (1080x1920) hota hai, lagbhag 30 second ka.

Format (har line alag, keys chhoti-badi dono chalti hain, jo part na ho use chhod do):
```
style: explainer
hook: Why your reels are *not getting* views?
views: 163 views
mistake: Title | before: ... | after: ... | note: ... | fix: ...
mistake: Title | before: ... | after: ... | note: ... | fix: ...
checklist: Ek - sub line | Doosra - sub line | Teesra - sub line
brand: NAME | tagline | + FOLLOW | chhoti line
```

- `hook:` ke `*...*` wale words red honge. Agar stars na ho to aakhri 2 words red honge.
- `mistake:` 5 tak. `before` ka text phone card mein dikhta hai, phir `after` ke saath switch hota hai. `note` card ke neeche (before ke waqt), `fix` card ke neeche (after ke baad).
- `checklist:` ke har item mein ` - ` se title aur sub line alag hoti hai. 5 tak.
- `brand:` ka pehla part naam hai (gold circle mein pehla akshar aata hai), dusra tagline, teesra button, chautha chhoti line.

Poora example (ye hi is video ka content hai):
```
style: explainer
hook: Why your reels are *not getting* views?
views: 163 views
mistake: A slow start | before: Hey guys, so... welcome back... | after: Stop making this mistake | note: Before the video even starts | fix: open with the payoff
mistake: No rhythm | before: Same shot, 0:00 to 0:05 | after: Cut on beat + speed ramp | note: One static shot feels slow | fix: Zoom in. Speed ramp. Repeat.
mistake: Weak captions | before: Small text, no contrast | after: Big bold captions | note: Hard to read on a phone | fix: Short lines, high contrast
checklist: Hook first - Cut the greeting | Cut with rhythm - Change the shot, ramp the speed | Captions people can read - Big text, high contrast
brand: NOOR EDITS | Edits that hold attention | + FOLLOW | Follow for more edit tips
```

Timeline: hook 4 s, har mistake 6.5 s, checklist 5 s, brand 4 s (thoda overlap hota hai). Fonts: Anton (titles), Noto Sans Bold (body), Noto Serif (brand), Noto Sans Devanagari (Hindi).

## Honest limits

- Ye AI nahi hai. Ye aapke likhe words ko animate karta hai, kahani khud nahi banata.
- Explainer style ek template jaisa hai: animation reference jaisa lagta hai, par har effect bilkul same nahi hota. Bokeh aur glow code se banaye jaate hain, photo nahi hai.
- Explainer ki length prompt ke hisaab se badalti hai (mistake jitne zyada, utna lamba).
- Repo public hai, isliye link wala koi bhi video dekh sakta hai.
- GitHub Actions ki free limits hain. Bahut zyada runs par GitHub ki fair-use limit lag sakti hai.
- Music ya awaaz nahi hai (video silent hai).

## Technical (for developers)

- `render/reel.py`: Python + Pillow (raqm for Devanagari shaping) + ffmpeg (H.264, 30 fps, no audio track).
- `fonts/`: Anton (titles), Noto Sans Bold and Noto Sans Devanagari Bold, Noto Serif (brand). All SIL Open Font License (licence files in `fonts/`).
- `render/explainer.py`: explainer style renderer (called from `render/reel.py` when style is explainer).
- `.github/workflows/reel.yml`: runs on ubuntu-latest, uploads the MP4 as a workflow artifact, publishes a GitHub Release `reel-<run number>`, and comments on issues.
- Local run: `REEL_PROMPT="Mehnat karo | Sabr rakho" REEL_STYLE=typography REEL_THEME=dark-gold REEL_RATIO=9:16 python3 render/reel.py --out out/test.mp4`
