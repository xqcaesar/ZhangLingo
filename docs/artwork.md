# ZhangLingo 美术与排版

这一版让六个入口各有一名向导。角色负责引导操作，地球、正文、词义和数据占据页面的主要位置。颜色之外，导航还保留图形、文字和当前页标记。装饰图在无障碍树中隐藏，功能图标由按钮或链接提供可读名称。

## 页面与资源

| 页面 | 角色 | 白天 | 夜间 |
| --- | --- | --- | --- |
| 探索 | 戴飞行镜的猫头鹰 | [云海](../static/art/sky.webp) | [星空](../static/art/night.webp) |
| 简报 | 记者狐狸 | [港城](../static/art/brief.webp) | [灯塔](../static/art/brief-night.webp) |
| 词本 | 学者猫 | [实验室](../static/art/words.webp) | [夜间实验室](../static/art/words-night.webp) |
| 清单 | 教练熊 | [跑道](../static/art/tasks.webp) | [夜跑](../static/art/tasks-night.webp) |
| 轻时 | 围巾企鹅 | [冰湾](../static/art/time.webp) | [极光](../static/art/time-night.webp) |
| 收藏 | 抱星星的小熊猫 | [阅读角](../static/art/saved.webp) | [灯下阅读](../static/art/saved-night.webp) |

[六个角色](../static/art/crew.webp)和[五类科研主题及熟记图案](../static/art/subjects.webp)都是 3 列 2 行的透明图集。上表的十二幅环境图和两张图集均使用内置图像生成工具制作，以下保留最终提示词。生成时没有提供个人日程、使用历史或账户内容。图片经本地编码后随程序分发。页面运行、切换外观和显示桌面提醒均不调用图像服务。

- [品牌头像](../static/art/owl.svg)、[导航图标](../static/art/navigation.svg)、[纸飞机](../static/art/airmail.svg)、[热气球](../static/art/balloon.svg)、[热榜](../static/art/trending.svg)和[闪卡纹样](../static/art/traces.svg)由 SVG 路径绘制。地图基于[原地理纹理](../static/geo/SOURCES.md)，文字和标记由客户端动态绘制。
- [shell.css](../static/css/shell.css) 将角色和场景分层。查看窄窗口时请同时检查标题换行、插画位置和按钮。角色图集边缘有少量手工对齐偏移，调整插画后请核对 `[data-actor]`。主题图标的取图规则位于 [words.css](../static/css/words.css)。
- Windows 的图标和弹窗使用同源静态导出。以 `owl.svg` 输出 192 和 512 像素 PNG。[ICO](../zhanglingo.ico) 包含 29 个透明的 32 位尺寸。16、20、24 像素单独使用[小尺寸头像](../static/art/owl-compact.svg)，保留清晰的飞行镜、眼睛高光和围巾。其余尺寸由品牌头像导出。构建环境中使用 sharp 0.35.6，运行 `node tests/build-icons.cjs` 即可重建 ICO。在 1536 × 1024 的角色图集中，依次从 (14,0)、(522,0)、(1019,0)、(0,512)、(494,512)、(1009,512) 各取 512 像素方块，输出 300 × 300 的 [PNG](../static/art/png/)。实际弹窗按显示器缩放渲染。原有的 `mascot-*.svg` 与 `sky-*.svg` 作为早期资源保留。
- 图像编码用 sharp 0.35.6，WebP 的 `quality` 设为 89，`effort` 设为 6，启用 `smartSubsample`。客户端和 Python 后台均无需安装 sharp。

## 字体和许可

西文沿用本地 [Nunito](../static/nunito.woff2) 3.602 可变字体，版权和字体许可见 [Nunito OFL](../static/nunito-OFL.txt) 与 [Google Fonts 源目录](https://github.com/google/fonts/tree/main/ofl/nunito)。汉字与全角标点使用 [Noto Sans SC](https://github.com/google/fonts/tree/main/ofl/notosanssc) 的[本地子集](../static/han.woff2)和 [OFL 许可](../static/han-OFL.txt)。通用界面图标沿用项目的[图标许可](../static/icons-LICENSE.txt)。

中文字体源文件为 `NotoSansSC[wght].ttf`，本次输入的 SHA-256 为 `A3041811A78C361B1DE50F953C805E0244951C21C5BD412F7232EF0D899AF0DA`。子集包括 GB 2312 一级汉字、前端和 Python 界面中的汉字、公开基础词表中的汉字、U+3000–303F 与 U+FF01–FF60 中的可用字符，成品字符表含 3,944 项。未覆盖的字由系统字体补齐。字体在 [desk.css](../static/desk.css) 按字符范围声明。更新时在工作目录以外准备源字体和字符表，使用 fontTools 4.61.1 及 Brotli 即可重新导出。

```powershell
pyftsubset NotoSansSC.ttf --text-file=NotoGlyphs.txt --flavor=woff2 --no-hinting --layout-features='' --output-file=han.woff2
```

## 最终生成提示词

角色、学科图标和两种天空各使用一段独立提示。其他日间场景将日间通用说明与该页场景说明拼接。对应的夜间图以该页的日间原图为编辑输入，拼接夜间通用说明和该页夜景说明。重新生成可能改变位置，需要再检查实际渲染结果。

<details>
<summary>角色图集 · crew.webp</summary>

```text
Use case: illustration-story. Asset type: one transparent PNG sprite sheet for an original bilingual learning/workspace application. This is the final UI illustration asset. Create ONE precision aligned LANDSCAPE image (3:2) with SIX full-body independent, completely separated, adorable animal mascot spot illustrations arranged in a regular invisible 3 COLUMN x 2 ROW GRID, each in the middle of its own equal SQUARE cell, abundant transparent margins between. No strokes or dividing lines for the grid. Make these a family of beautifully ART DIRECTED, iconic modern character designs with strong compact silhouettes, ultra clean rounded geometric shapes, smooth dimensional forms like delightful premium vector stickers with gentle light from upper left, saturated local colors, delicate inner highlights, precise two-tone cel shading with a soft touch of color gradients, dark navy espresso oval eyes with big white pin highlights, peachy cheek blush, tiny happy smiles. Charming and confident, NOT busy, all read clearly at 96px high. No black heavy outlines, no white sticker border, no realistic fur, no grain, no text, no letter, no logo, no watermark, no ground, NO cast shadow beneath their feet. Only the six characters each holding their one role prop. Faces should be quite large with short chubby bodies, two visible feet, each character a distinct pose, engaging and lively.
Top LEFT: vivid fresh leaf green and darker emerald little round OWL explorer angled slightly toward the RIGHT, large creamy heart-shaped face, two pointed ear tufts, vintage teal and golden bronze aviator goggles perched up on the forehead NEVER covering the eyes, tangerine flowing scarf trailing to the left in the wind. One wing open in an inviting wave, holding a tiny beautiful blue Earth globe with green land in its other wing. Golden feet.
Top MIDDLE: gorgeous coral-red / orange FOX reporter, large triangular ears and a bushy white-ended tail, white muzzle, little royal blue journalist newsboy cap tilted, holding a small charcoal and coral reporter microphone as if speaking, smiling open mouth. Faces slightly LEFT.
Top RIGHT: golden yellow ginger striped TABBY CAT scholar with cream belly, elegant oversized perfectly round purple glasses, small purple graduation cap, holding an open lavender book facing itself, curved striped tail, looking up and smiling.
Bottom LEFT: warm caramel BROWN BEAR coach with round ears, bright blue sporty headband with a white stripe, blue zip track jacket, holding a white clipboard with a large single simple turquoise tick checkmark graphic, other paw raised in a confident encouraging fist. Faces slightly LEFT.
Bottom MIDDLE: round ultra adorable deep midnight blue and white PENGUIN with a little tuft and bright coral knitted scarf, carrot-yellow feet and bill, sitting holding a small circular turquoise analog alarm clock with two hands between flippers. Very simple.
Bottom RIGHT: fluffy cinnamon RED PANDA with signature white cheek markings, small rounded triangular ears with white rims, dark paws, and a large sweeping ringed russet and maroon tail, hugging a single luminous plump GOLDEN STAR to its chest, sitting. Faces slightly LEFT.
Each animal 80 percent of its cell height. Absolutely transparent background, exactly SIX charming crisp polished designs, full colored with no cropping even the props.
```

</details>

<details>
<summary>科研图集 · subjects.webp</summary>

```text
Use case: stylized-concept. Asset: lightweight transparent sprite atlas for a research English flashcard app. Produce ONE precision layout PNG atlas. Overall landscape 3:2 aspect ratio transparent canvas. EXACTLY six separate tactile 3D icon objects, arranged uniformly on a rigid invisible grid of THREE columns by TWO rows. Each cell is a perfect square with a fully transparent padding of at least 12% of cell width on all four sides. Each object's center of mass aligns to center of its cell. Objects 70-76% of cell size. At 1536 x 1024 centers are (256,256), (768,256), (1280,256), (256,768), (768,768), (1280,768). No touching or overlapping icons.
Art direction: charming premium polished 3D miniatures for an educational desktop product. Rounded simplified geometry, gentle depth, saturated and harmonious vibrant colors, immaculate satin polymer and ceramic materials, luminous edge reflections, softbox from upper-left, restrained bounces, crisp silhouettes, instantly readable at 42px. Slightly isometric playful 3/4 angles. Rich intentional but not busy details. No text anywhere.
Top left: a gorgeous royal blue square microprocessor chip tilted into a diamond, cyan inset chip die with successive layers, tiny short golden horizontal contact pins on all four sides. No logos.
Top middle: thermophysics symbol, an orange coral copper heatsink base with broad cooling fins and exactly three orange heat waves rising vertically above it. Elements visually grouped.
Top right: green emerald PCB board in slight perspective with a small dark chip and bright mint and gold circuit paths with round nodes, compact, all on one board.
Bottom left: violet purple AI robot head, domed violet helmet, glossy midnight face screen with two small cyan luminous oval eyes and tiny friendly cyan smile, little ears and golden antenna.
Bottom middle: warm honey-yellow open book with cream blank pages and a vermilion bookmark.
Bottom right: beautiful little fanned stack of two ivory flashcards with lavender-purple edges and a jade green round badge with white checkmark overlapping lower right.
Absolute constraints: isolated on transparent alpha with no backdrop, no fake checkerboard or floor, no glow, no surrounding shadows, no floating crumbs, no sparkles, no text, no letters or numbers, no bounding boxes or borders or separators, no watermark.
```

</details>

<details>
<summary>探索日间天空 · sky.webp</summary>

```text
Use case: illustration-story
Asset type: immersive sky BACKGROUND plate behind an interactive 3D globe UI, square 1:1 framing. The globe, any characters, buttons, headings, plane and map details will be rendered separately, draw ONLY the sky. Art-direct a breathtaking yet clean cheerful daytime high altitude sky over an endless sea of soft clouds. Premium polished stylized 3D illustration for a whimsical travel and learning app, beautifully soft rounded well-designed cloud shapes with dimensional soft shading and sunlit tops. A luminous seamless gradient of saturated sky azure blue at top into clear light cyan turquoise midway into very pale blue near the low horizon, well-lit and airy. Slight golden-white sun glow in the upper LEFT corner OUTSIDE frame, a few very soft broad diagonal light rays from the top left. At the very bottom is a deep bank of white and pale blue rolling puffy cumulus clouds stretching over the horizon, piling up at the two bottom corners as if looking down from an airplane above the clouds. Larger billowing white cumulus cloud towers entering the frame from the left edge at 30% height, and the right edge at 50% height. One or two tiny floating clouds in the distance near the top corners. Clear white highlight on the tops, softly beveled light turquoise and periwinkle shadows, muted blue undertones, soft shafts of daylight between clouds. Stylized and clean and graphically simple, elegant picture-book shapes like molded soft foam, not realistic, not noisy. Broad shapes, gradients and depth, no outlines. Keep center 70 percent empty clear blue sky. Designed professionally to sit behind UI, avoid distraction and avoid fine detail.
Constraints: Sky only. No text, no sparkles, no stars, no sun disc, no planets, no animals, no balloons or planes, no people, no interface, no objects, no mountains, no horizon line of land or water, no rounded frame, no signatures. Edge to edge.
```

</details>

<details>
<summary>探索夜间天空 · night.webp</summary>

```text
Use case: illustration-story
Asset type: beautiful dark navy sky BACKGROUND plate behind a 3D globe in a premium night-mode learning UI. Square, full-bleed edge to edge. Draw ONLY THE SKY, the earth and the interface will be added separately. High above an endless sea of moonlit pillowy clouds in the deep blue twilight sky, looking out from an airplane. Beautiful art-directed stylized 3D picture-book world, soft sculpted puffy cumulus silhouettes illuminated at their edges by magical periwinkle moonlight. Very bottom 12 percent and edges: deep indigo and blue-violet billowy rounded clouds piling up at the corners with a couple of cyan lit edges, soft haze luminous on the low horizon. Across the very top of the sky a VERY SOFT sweep of luminous teal blue northern lights that blends seamlessly into the deep midnight navy-blue night sky gradient. A handful of delicate white stars, very few 4-point sparkles, one or two very small silver meteor streaks in the distance high near the top right. Clean, expansive and peaceful, velvety rich deep colors and smooth gradients. Broad shapes with some depth and NO busy detail. Very restrained lighting. Keep the center 70 percent empty dark navy blue sky.
Constraints: No moon, no sun, no planets or globes, no people, no animals, no landscapes, no land or mountains, no planes or balloons, no interface, no logos or text, no frames, no watermark. Premium illustration for web.
```

</details>

<details>
<summary>日间通用说明</summary>

```text
Use case: illustration-story. Asset type: original edge-to-edge decorative environment plate for the RIGHT side of the header in a charming premium productivity app. A very wide, panoramic cinema banner, 3:1 ratio. Pure scene illustration seen at eye level, immersive, happy, clean. A high-end art-directed modern stylized 3D picture book aesthetic like a miniature world of charming matte, softly beveled, softly shaded, chunky simple forms, with gently colored shadows. Clear, crisp iconic silhouettes, smooth carefully controlled gradients, daylight, a few tiny four-point glints floating in the air. Designer composition with big forms and very intentional negative space. Keep it elegant, graphically bold, uncluttered and instantly readable at small scale. NO people, NO faces, NO animals or other characters at all, NO screens, NO text/lettering/numbers of any kind, no logos or watermarks, no user interface, no borders. Entire image landscape full bleed. This image is ONLY the environment. In CSS a mascot will be added to the foreground AFTERWARDS, so leave the area around 65% across from left very empty with a soft pale backdrop and an unbroken horizontal surface below at 84% height for it to stand on. Props should be arranged around this open space. Keep important elements in the middle 75% vertically.
```

</details>

<details>
<summary>简报 · brief.webp</summary>

```text
Scene: sunlit, beautifully composed early morning at a magical mini coastal CITY, all in coral, soft apricot orange, candy salmon, and muted warm pink. A friendly stylized illustrated view from an open-air urban rooftop TV news studio terrace. In the background, a tiny glowing pale-yellow morning sun, a few beautiful fat ivory clouds and a flock of 3 tiny dark stylized seagulls over a layered pink city skyscraper silhouette, river bay and a distant arched bridge. At 37% across, an iconic little cluster of peachy mini highrises with few well-spaced cream square windows along the bay and a cute red and ivory radio broadcast tower with 2 simple curved waves on both sides above the city as focal point. At the far right edge a bright red classic post box with a single slightly protruding white envelope with blue and red striped edges, beside a little shrub. In the foreground an empty matte coral-colored rooftop platform with a short pale parapet wall covering the lower 22%, sunlit reflections. Be sure to leave uncluttered pale open space at 65% across, soft sky behind for a character to be placed later. The entire leftmost quarter is pale peach with very little detail. Cozy, energetic, celebratory and optimistic. All important objects fully visible, no signage, no letters, NO words.
```

</details>

<details>
<summary>词本 · words.webp</summary>

```text
Scene: a delectable LAVENDER pastel science laboratory on a sunny day, themes of magical chemistry and academic study, periwinkle and lilac with turquoise highlights and a few warm buttery yellow accents. Main floor is a pale lilac sunlit tabletop in the foreground, covering the lower 26% of the picture, clear at the center-right for a mascot to stand later. A generous soft glow from a huge very pale star-dotted lavender window behind, with minimal pale bookshelves at extreme outer edges, one hint of an arched window. Props on the left at 38% from the left edge: 3 thick textbooks in purple and ivory stacked, yellow bookmark, a single large charming conical glass Erlenmeyer flask filled with sparkling turquoise liquid with a few floating bubbles above. Right foreground at 88% across: an iconic cute tabletop 3D pastel-purple atom model on a little circular stand with 3 small orbiting gold & pink spheres, next to a couple of violet pencils lying down. A few tiny yellow sparkles. The books and flask must be clearly separated from the model on the RIGHT by a generous EMPTY space at 65%. The entire leftmost quarter is pale glowing lavender with almost no detail. Focused art direction with subtle depth and a dreamy atmosphere.
```

</details>

<details>
<summary>清单 · tasks.webp</summary>

```text
Scene: bright morning in an adorable collegiate outdoor athletics park for the productivity planner. Palette pastel cornflower blue, clean cobalt, mint green and flashes of tangerine. Clear sky-blue gradient with a couple of delightful white rounded clouds and a small white and blue folded paper airplane soaring in top right with a short looping white dotted trail. In middle distance, rolling mint-green hills and round trees, a distant white campus with blue roofs, softly faded and simple. A clean pastel-blue running track curves across the foreground with 2 pure white curved lane lines. On the left at 36% across the image, a big iconic three-dimensional desk calendar, an adorable freestanding square white tear-off calendar with blue trim and two small golden ring bindings on top, a single simple big GREEN CHECKMARK tick icon only on it, NO numbers or writing. A bright yellow thick pencil lies beside this calendar. On the far right, one small pair of orange training cones with a single white stripe each, with a shrub, stadium floodlights far away in the background. No signage, no logos. Leave the blue running track between the calendar and cones completely clear and empty for a mascot to be placed on it afterwards. Leave the leftmost quarter very pale misty sky blue, few details. Decorative, uplifting and delightfully playful, made of soft matte clay-like shapes.
```

</details>

<details>
<summary>轻时 · time.webp</summary>

```text
Scene: luminous, sunlit polar bay of the purest glacial cyan and aquamarine, powdery blue and white snowy rounded mountain peaks, an adorable scene in a cheery simplified designer toy world. A large glistening flat pale blue-white ice floe with a softly rounded edge stretches across the foreground, its surface at 84% height at the center-right. Behind it is beautiful blue water with simple sun sparkles and a few tiny floating icebergs. Center-right very bare for a character to be added later. At 34% left of center, a full warm golden-yellow sun low over some soft blue 3D snowcapped mountains, a couple of white puffy stylized clouds and two tiny gull silhouettes overhead. At 85% far right of scene: a charming little arctic research station lighthouse on top of snowy slopes, white with bright orange-red stripes, a teal roof, warm yellow window, few small snow-covered rocks. A couple of small glints scattered across the icy blue sky. The left quarter of the composition is pale, misty and very simple. Strong light and shadow modeling with luminous bounce light, quiet depth. No trees, no characters, no text.
```

</details>

<details>
<summary>收藏 · saved.webp</summary>

```text
Scene: a dreamily cozy, sunlit private reading nook in a bright storybook house. A single large softly glowing arched window looking out on a golden autumn tree canopy in the mid-background, with creamy sunlight coming through and soft narrow bars of light on the smooth honey-colored wooden table in the foreground, floor of scene at 84% height. Background in pastel custard yellows, amber, ivory, pale apricot and warm blonde maple, warm light glints in the air. At about 34% across from left a charming stack of 3 chunky closed books bound in teal, ivory and golden pumpkin with a bright red ribbon bookmark, topped by a cute cream ceramic plant pot with a tiny succulent. At the far right edge: a bookcase with 5 thick plump books in muted mostly warm colors, one sage green, a little golden star pendant, in front at base of case is a small coral-red tea mug with one simple ivory heart symbol and steam. NO writing or letters of any kind. Leave a lot of empty unbroken warm pale background between the book stack and the mug at 65% of frame from left so a character can be added on the table later. The leftmost quarter of the composition is nearly solid pale yellow, very softly lit, almost no details. Warm and delightful, happy place.
```

</details>

<details>
<summary>夜间通用编辑说明</summary>

```text
Use case: lighting-weather. Input image 1 is the edit target, a wide UI background plate. Create the NIGHT MODE variant of this exact illustration. Preserve the same delightful designer 3D art style, exact 3:1 panorama, perspective, all props, silhouettes, relative sizes and positions including the completely empty center-right space. No cropping, no extra foreground objects. Change only time of day, palette, lighting and the atmosphere. Make it a magical, deeply colored and soothing late night vignette, not a dark overlay. Night shadows are rich indigo, navy and deep ultramarine, with beautifully luminous small warm accents, airy starry sky with a handful of four-point stars, soft light on edges, deep dark silhouettes with readable color. For a dark UI, avoid broad bright areas. Entire leftmost quarter must be very dark, smooth muted color that blends into the UI. No words or numbers, no logos, no person or characters or faces.
```

</details>

<details>
<summary>简报 · brief-night.webp</summary>

```text
A beautiful harbor during blue hour, jewel-toned deep midnight-blue sky fading into a thin coral-pink glow over the horizon. Some golden lit windows and bridge lights twinkle and gently reflect in the bay. A thin warm ivory crescent moon replaces the sun, the broadcast tower is lit coral red. The terrace, mailbox, bushes and the glass buildings are moonlit in indigo, burgundy and deep raspberry-red, with a whisper of rose rim light. Left quarter dark aubergine. Serene, cozy, polished, not busy.
```

</details>

<details>
<summary>词本 · words-night.webp</summary>

```text
A magical twilight laboratory at night. The sky through the big window is deep ultramarine with constellations and a couple of very subtle shooting stars. Soft violet light on this lilac desk and books, bright turquoise potion in the beaker has an internal cyan luminous glow gently illuminating the surroundings. A couple of the atom model spheres and small golden sparkles are softly glowing. Rich ink purple at left edge. Keep it beautiful yet very simple and quiet.
```

</details>

<details>
<summary>清单 · tasks-night.webp</summary>

```text
A gorgeous midnight blue campus, windows of the main building glowing gold and the stadium lights shining softly over a deep cobalt running track. Rich sapphire and aqua rim light on the trees and calendar. The calendar page is moonlit soft pale blue with a mint green ticking mark well visible in the dark. Tiny soft amber fireflies. A few stars over the hills, keep the right white paper airplane and loop trail. Midnight navy on the left edge. Rich, serene, charming, sharp, uncluttered late night atmosphere.
```

</details>

<details>
<summary>轻时 · time-night.webp</summary>

```text
A tranquil arctic night. A luminous silky turquoise northern lights aurora arcs gracefully over midnight indigo mountains, teal reflections on deep water, blue moonlit ice. The lighthouse shines a gentle warm beam. A tiny ivory crescent moon instead of the sun. Keep the extreme left quarter dark blue.
```

</details>

<details>
<summary>收藏 · saved-night.webp</summary>

```text
A cozy warmly lit book nook after dark. The window sees stars in a navy sky through amber autumn leaves. Deep plum brown walls and walnut surface, golden light pools gently from the hanging golden star lamp at upper right, tiny glowing sparkles and a few golden fireflies, magical warmth. The open book and tea mug are cast in warm soft light, and the center-right tabletop stays empty.
```

</details>
