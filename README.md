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

- **style**: `typography` (kinetic text), `2d` (flat scenes + text), `both-mixed` (ek typography, ek 2d, baari baari).
- **theme**: `dark-gold`, `neon`, `pastel`, `mono`, `sunrise`.
- **ratio**: `9:16` (reels/shorts, default), `1:1`, `16:9`.

2D scenes ke keywords (Hindi, Hinglish, English dono chalte hain): suraj/sun, chand/raat/moon, tare/stars, baadal/cloud, barish/rain, pahad/mountain, ped/tree, paani/nadi/sea, dil/pyaar/heart, shehar/city, masjid/eid/mosque, phool/flower. Kuch match na ho to ek default countryside scene banta hai.

Har scene lagbhag 2.5 se 3.5 second ka hota hai (words ke hisaab se). Maximum 12 scenes.

## Honest limits

- Ye AI nahi hai. Ye aapke likhe words ko animate karta hai, kahani khud nahi banata.
- Repo public hai, isliye link wala koi bhi video dekh sakta hai.
- GitHub Actions ki free limits hain. Bahut zyada runs par GitHub ki fair-use limit lag sakti hai.
- Music ya awaaz nahi hai (video silent hai).

## Technical (for developers)

- `render/reel.py`: Python + Pillow (raqm for Devanagari shaping) + ffmpeg (H.264, 30 fps, no audio track).
- `fonts/`: Noto Sans Bold and Noto Sans Devanagari Bold (SIL Open Font License).
- `.github/workflows/reel.yml`: runs on ubuntu-latest, uploads the MP4 as a workflow artifact, publishes a GitHub Release `reel-<run number>`, and comments on issues.
- Local run: `REEL_PROMPT="Mehnat karo | Sabr rakho" REEL_STYLE=typography REEL_THEME=dark-gold REEL_RATIO=9:16 python3 render/reel.py --out out/test.mp4`
