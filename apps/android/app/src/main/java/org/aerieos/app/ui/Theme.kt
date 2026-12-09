// The app's colors, as the dashboard's schemes: the same twelve the
// gear offers there, by the same names and the same hexes, both halves (the
// design record's themes, which docs/design-language.md is written from;
// tools/app-schemes.py writes the table below from it), chosen under More
// and kept on the device. Every screen reads the tokens below,
// which read the scheme in front, so choosing one repaints the app.
//
// Two tokens are made rather than named, as the stylesheet makes them: the
// sunk ground is the panel darkened by 12%, and what a filled accent
// surface is, is the accent darkened by 40% with its lightness capped, so
// ink on it stays readable under the bright accents.
package org.aerieos.app.ui

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp

// One half of a scheme: its nine named colors and the two it makes. The
// dark half darkens the panel for the sunk ground and fills an accent
// surface with the second color darkened (capped, so ink stays readable);
// the light half darkens the panel less and tints it with the second color,
// the ink on it, as the stylesheet's light half does.
class Half(bg: Long, panel: Long, ink: Long, dim: Long, line: Long,
           accent: Long, warn: Long, bad: Long, note: Long, val light: Boolean = false,
           lit: Long = note) {
    val bg = Color(bg)
    val panel = Color(panel)
    val ink = Color(ink)
    val dim = Color(dim)
    val line = Color(line)
    val accent = Color(accent)
    val warn = Color(warn)
    val bad = Color(bad)
    val note = Color(note)
    val sunk = lerp(this.panel, Color.Black, if (light) .05f else .12f)
    val lit = Color(lit)     // what fills a pressed thing: the second color, but for Default's copper and Nostromo's accent
    val accentDeep = if (light) lerp(this.panel, this.lit, .16f) else deep(this.lit)
    val pass = if (light) Color(0xFF1A7F37) else Color(0xFF3FB950)
}

class Scheme(val name: String, val dark: Half, val light: Half)

private fun deep(c: Color): Color {
    val d = lerp(c, Color.Black, .40f)
    val light = 0.2126f * d.red + 0.7152f * d.green + 0.0722f * d.blue
    val cap = .22f
    return if (light <= cap) d else Color(d.red * cap / light, d.green * cap / light, d.blue * cap / light)
}

object Schemes {
    val all = listOf(
        Scheme("Default",
            Half(0xFF0F192E, 0xFF28354F, 0xFFEDF4FF, 0xFFB2C2DB, 0xFF506995, 0xFF00C1FD, 0xFFFBBF24, 0xFFFF858D, 0xFF4EAFFF, lit = 0xFFFF8F4A),
            Half(0xFFDEE3EA, 0xFFFFFFFF, 0xFF101925, 0xFF4C596D, 0xFFA8B5C8, 0xFF0059C8, 0xFF725C00, 0xFFC10015, 0xFF0060B5, light = true, lit = 0xFFB8470F)),
        Scheme("Abyss",
            Half(0xFF0D1C20, 0xFF26393F, 0xFFE7F7F9, 0xFFADC6CA, 0xFF4B707A, 0xFF00D3E4, 0xFFFBBF24, 0xFFFF858D, 0xFFFA77ED),
            Half(0xFFDEE4E4, 0xFFFFFFFF, 0xFF131A1B, 0xFF4E5B5C, 0xFFA7B8BC, 0xFF006974, 0xFF725C00, 0xFFC10015, 0xFFAD009D, light = true)),
        Scheme("Carbon",
            Half(0xFF19181F, 0xFF35353B, 0xFFF3F3F5, 0xFFC0C0C8, 0xFF676775, 0xFFFF817F, 0xFFFBBF24, 0xFFFF858D, 0xFF00E2CD),
            Half(0xFFE2E2E6, 0xFFFFFFFF, 0xFF181819, 0xFF57575C, 0xFFB3B3BB, 0xFFC10029, 0xFF725C00, 0xFFC10015, 0xFF006B61, light = true)),
        Scheme("Ember",
            Half(0xFF201712, 0xFF3E332C, 0xFFFDF1E5, 0xFFD0BDAC, 0xFF7B644B, 0xFFFF862A, 0xFFFBBF24, 0xFFFF858D, 0xFF00DEE8),
            Half(0xFFE7E2DF, 0xFFFFFFFF, 0xFF1D1712, 0xFF60564D, 0xFFBCB2A7, 0xFFA34100, 0xFF725C00, 0xFFC10015, 0xFF00696F, light = true)),
        Scheme("Ice",
            Half(0xFF121B21, 0xFF2A3740, 0xFFEBF5FD, 0xFFB4C4CB, 0xFF536C81, 0xFF00CFFB, 0xFFFBBF24, 0xFFFF858D, 0xFFB198FF),
            Half(0xFFDFE4E7, 0xFFFFFFFF, 0xFF15191D, 0xFF515A5D, 0xFFABB6C0, 0xFF006885, 0xFF725C00, 0xFFC10015, 0xFF6538E5, light = true)),
        Scheme("Moss",
            Half(0xFF101C17, 0xFF293A2D, 0xFFEDF7ED, 0xFFB6C6B9, 0xFF54715D, 0xFF00DE7E, 0xFFFBBF24, 0xFFFF858D, 0xFFB89AFF),
            Half(0xFFDEE5E2, 0xFFFFFFFF, 0xFF151A15, 0xFF525B54, 0xFFACB8AF, 0xFF006E3A, 0xFF725C00, 0xFFC10015, 0xFF6F35E2, light = true)),
        Scheme("Nocturne",
            Half(0xFF181827, 0xFF333349, 0xFFF3F2FF, 0xFFBFBCE0, 0xFF636392, 0xFFAF98FF, 0xFFFBBF24, 0xFFFF858D, 0xFF00E5B2),
            Half(0xFFE1E3E8, 0xFFFFFFFF, 0xFF181720, 0xFF575669, 0xFFB1B2C6, 0xFF7137DE, 0xFF725C00, 0xFFC10015, 0xFF006C4F, light = true)),
        Scheme("Nostromo",
            Half(0xFF0E1114, 0xFF20262B, 0xFFE3E9ED, 0xFF9EACB6, 0xFF3A4650, 0xFFF2A516, 0xFFFBBF24, 0xFFFF858D, 0xFF6FB7F2, lit = 0xFFF2A516),
            Half(0xFFDCDFDA, 0xFFF6F6F2, 0xFF20262A, 0xFF525C62, 0xFFC2C7C0, 0xFFA83612, 0xFF725C00, 0xFFC10015, 0xFF1F5F8F, light = true, lit = 0xFFA83612)),
        Scheme("Plum",
            Half(0xFF1F1526, 0xFF3B3045, 0xFFFBEFFF, 0xFFCDB8D7, 0xFF795B89, 0xFFE87AFD, 0xFFFBBF24, 0xFFFF858D, 0xFF2DE78D),
            Half(0xFFE4E1E7, 0xFFFFFFFF, 0xFF1C161E, 0xFF5E5364, 0xFFBCAFC3, 0xFF992AAC, 0xFF725C00, 0xFFC10015, 0xFF006E36, light = true)),
        Scheme("Rust",
            Half(0xFF201714, 0xFF3E322E, 0xFFFEF0ED, 0xFFCFBCB7, 0xFF815F5B, 0xFFFF8662, 0xFFFBBF24, 0xFFFF858D, 0xFF35E3B9),
            Half(0xFFE7E2E1, 0xFFFFFFFF, 0xFF1D1715, 0xFF5F5653, 0xFFBFB0AE, 0xFFAE3300, 0xFF725C00, 0xFFC10015, 0xFF006C51, light = true)),
        Scheme("Sepia",
            Half(0xFF1E1911, 0xFF3B3529, 0xFFFEF2DD, 0xFFCEBFA6, 0xFF77664A, 0xFFEBB000, 0xFFFBBF24, 0xFFFF858D, 0xFF00E2CE),
            Half(0xFFE5E3DF, 0xFFFFFFFF, 0xFF1C180E, 0xFF5F574A, 0xFFBAB4A7, 0xFF7D5800, 0xFF725C00, 0xFFC10015, 0xFF006C61, light = true)),
        Scheme("Slate",
            Half(0xFF151922, 0xFF2F3641, 0xFFEEF4FB, 0xFFBAC2CB, 0xFF5D6A7A, 0xFF6FA9FF, 0xFFFBBF24, 0xFFFF858D, 0xFF97DD24),
            Half(0xFFE1E3E7, 0xFFFFFFFF, 0xFF16191C, 0xFF54595D, 0xFFAEB5BC, 0xFF0B5BC1, 0xFF725C00, 0xFFC10015, 0xFF416A00, light = true)),
    )
    var current by mutableStateOf(all[0])
        private set
    // Dark, Light or System, as the dashboard's gear offers beside the scheme;
    // System follows the phone, told by the theme as it composes.
    val modes = listOf("Dark", "Light", "System")
    var mode by mutableStateOf("Dark")
        private set
    var systemDark by mutableStateOf(true)
    val half: Half get() = if (mode == "Light" || (mode == "System" && !systemDark)) current.light else current.dark

    // A kept "Fern" is Nostromo, whose colors it was.
    fun pick(name: String) {
        val want = if (name == "Fern") "Nostromo" else name
        current = all.firstOrNull { it.name == want } ?: all[0]
    }

    fun pickMode(name: String) {
        mode = if (name in modes) name else "Dark"
    }
}

// ---- the tokens, read from the scheme in front ------------------------------
val Bg: Color get() = Schemes.half.bg
val Panel: Color get() = Schemes.half.panel
val Sunk: Color get() = Schemes.half.sunk
val Line: Color get() = Schemes.half.line
val Ink: Color get() = Schemes.half.ink
val Dim: Color get() = Schemes.half.dim
val Accent: Color get() = Schemes.half.accent      // the scheme's one color
val AccentDeep: Color get() = Schemes.half.accentDeep    // what a filled accent surface is
val Warn: Color get() = Schemes.half.warn
val Bad: Color get() = Schemes.half.bad
val Note: Color get() = Schemes.half.note
val Ok: Color get() = Schemes.half.pass   // one green in every scheme, as the dashboard's --pass

// The badge palette, the same on every scheme (the design's rule badges).
val Purple = Color(0xFFB79AE0)
val Green2 = Color(0xFF7FC08A)
val Blue2 = Color(0xFF77B7E8)
val Gold = Color(0xFFD8B25C)
val Red2 = Color(0xFFE0796F)
