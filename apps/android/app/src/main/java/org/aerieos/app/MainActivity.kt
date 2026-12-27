// The app: one activity, a bottom bar, and screens for what the dashboard's
// sidebar and notebook do, minus the terminals. A session's Claude and its
// shell are the browser's; everything else (projects, the notebook, the
// approvals, the nodes, the accounts, your profile) is here, in the shape
// an Android app takes rather than the tabs a browser page needs.
package org.aerieos.app

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.fragment.app.FragmentActivity
import androidx.biometric.BiometricManager
import androidx.biometric.BiometricPrompt
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.material3.Button
import androidx.compose.runtime.key
import androidx.compose.ui.Alignment
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Build
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.List
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Shapes
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.unit.dp
import org.aerieos.app.ui.AccentDeep
import org.aerieos.app.ui.Bg
import org.aerieos.app.ui.Bad
import org.aerieos.app.ui.Dim
import org.aerieos.app.ui.Ink
import org.aerieos.app.ui.Line
import org.aerieos.app.ui.Note
import org.aerieos.app.ui.Panel
import org.aerieos.app.ui.Sunk
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.SideEffect
import androidx.compose.ui.graphics.toArgb
import androidx.compose.runtime.LaunchedEffect
import androidx.lifecycle.repeatOnLifecycle
import org.aerieos.app.ui.Warn
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.core.content.ContextCompat
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import org.aerieos.app.ui.ApprovalsScreen
import org.aerieos.app.ui.HomeScreen
import org.aerieos.app.ui.JobsScreen
import org.aerieos.app.ui.WhatsNewScreen
import org.aerieos.app.ui.LoginScreen
import org.aerieos.app.ui.MoreScreen
import org.aerieos.app.ui.NodesScreen
import org.aerieos.app.ui.PhoneScreen
import org.aerieos.app.ui.ProfileScreen
import org.aerieos.app.ui.ProjectScreen
import org.aerieos.app.ui.ToolsScreen
import org.aerieos.app.ui.UsersScreen

// A FragmentActivity rather than a ComponentActivity: BiometricPrompt (the
// app's lock) is a fragment of the activity it is shown over.
class MainActivity : FragmentActivity() {
    private val askNotifications = registerForActivityResult(ActivityResultContracts.RequestPermission()) {}
    // The lock: locked every time the app leaves the screen, and the
    // phone's own lock asked for when it comes back, while the setting is
    // on. `prompting` keeps the credential screen (its own activity on
    // older Android) from reading as the app leaving.
    val locked = mutableStateOf(true)
    private var prompting = false
    // What a note's press asks for, its screen and its dashboard, until the
    // app has gone to it. The content is set once and reads it here:
    // content set again is another tree in the first one's place, and where
    // the person is, an open terminal included, goes with the first.
    val asked = mutableStateOf(Asked())

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            askNotifications.launch(Manifest.permission.POST_NOTIFICATIONS)
        asked.value = askedOf(intent)
        setContent { AerieApp(this) }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        asked.value = askedOf(intent)
    }

    private fun askedOf(i: Intent) = Asked(i.getStringExtra("screen") ?: "", i.getStringExtra("pairing") ?: "")

    /** The app has gone where the note asked: turning the phone, or putting
     *  another dashboard in front, does not go there again. */
    fun went() {
        intent.removeExtra("screen")
        intent.removeExtra("pairing")
        asked.value = Asked()
    }

    override fun onStart() {
        super.onStart()
        if (Store(this).lock && locked.value) unlock() else locked.value = false
    }

    override fun onStop() {
        super.onStop()
        if (!prompting) locked.value = true
    }

    /** Ask for the phone's lock. Canceled or failed, the app stays veiled
     *  with an Unlock button, and nothing of it is shown. */
    fun unlock() {
        if (prompting) return
        prompting = true
        val prompt = BiometricPrompt(this, ContextCompat.getMainExecutor(this),
            object : BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                    prompting = false; locked.value = false
                }
                override fun onAuthenticationError(code: Int, msg: CharSequence) { prompting = false }
            })
        prompt.authenticate(BiometricPrompt.PromptInfo.Builder()
            .setTitle("Unlock AerieOS")
            .setSubtitle("Your fingerprint, face or phone PIN")
            .setAllowedAuthenticators(allowed())
            .build())
    }

    companion object {
        /** The lock kinds the phone may answer with: a strong biometric or
         *  the device credential, which Android pairs only from 11 on; a
         *  weaker biometric with the credential before that. */
        fun allowed(): Int =
            if (Build.VERSION.SDK_INT >= 30) BiometricManager.Authenticators.BIOMETRIC_STRONG or BiometricManager.Authenticators.DEVICE_CREDENTIAL
            else BiometricManager.Authenticators.BIOMETRIC_WEAK or BiometricManager.Authenticators.DEVICE_CREDENTIAL
        /** Whether this phone has a lock to ask for. */
        fun canLock(context: android.content.Context): Boolean =
            BiometricManager.from(context).canAuthenticate(allowed()) == BiometricManager.BIOMETRIC_SUCCESS
    }
}

// The dashboard's own schemes (ui/Theme.kt holds them and the tokens; the
// one in front is chosen under More), so the app reads as the same thing: a filled accent surface is the deep green with
// ink on it, the surface is the panel color, the edge is the line token,
// and the corners are the site's two radii. The site is dark by design and
// so is this; a light system setting still gets a readable page rather than
// a second design.
@Composable
fun AerieTheme(content: @Composable () -> Unit) {
    // The dashboard's palette, the half the person chose: the screens paint
    // their panels and text from the tokens directly, and Material's scheme
    // underneath is the same half, so a light system setting never puts
    // black headings on a dark page or the other way round. System follows
    // the phone.
    val sysDark = androidx.compose.foundation.isSystemInDarkTheme()
    SideEffect { org.aerieos.app.ui.Schemes.systemDark = sysDark }
    val light = org.aerieos.app.ui.Schemes.half.light
    // The status bar's ground is the page's, and its icons dark on a light one.
    val view = androidx.compose.ui.platform.LocalView.current
    if (!view.isInEditMode) SideEffect {
        val w = (view.context as? android.app.Activity)?.window ?: return@SideEffect
        @Suppress("DEPRECATION")
        w.statusBarColor = Bg.toArgb()
        @Suppress("DEPRECATION")
        w.navigationBarColor = Bg.toArgb()
        w.decorView.setBackgroundColor(Bg.toArgb())
        androidx.core.view.WindowCompat.getInsetsController(w, view).apply {
            isAppearanceLightStatusBars = light; isAppearanceLightNavigationBars = light
        }
    }
    val scheme = if (light) lightColorScheme(
        primary = AccentDeep, onPrimary = Ink, primaryContainer = AccentDeep, onPrimaryContainer = Ink,
        secondary = Note, secondaryContainer = AccentDeep, onSecondaryContainer = Ink,
        tertiary = Note, background = Bg, onBackground = Ink, surface = Panel, onSurface = Ink,
        surfaceVariant = Sunk, onSurfaceVariant = Dim, surfaceContainer = Panel,
        surfaceContainerHigh = Panel, surfaceContainerHighest = Panel, surfaceContainerLow = Bg, outline = Line, outlineVariant = Line,
        error = Bad, onError = Panel)
    else darkColorScheme(
        primary = AccentDeep, onPrimary = Ink, primaryContainer = AccentDeep, onPrimaryContainer = Ink,
        secondary = Note, secondaryContainer = AccentDeep, onSecondaryContainer = Ink,
        tertiary = Note, background = Bg, onBackground = Ink, surface = Panel, onSurface = Ink,
        surfaceVariant = Sunk, onSurfaceVariant = Dim, surfaceContainer = Panel,
        surfaceContainerHigh = Panel, surfaceContainerHighest = Panel, surfaceContainerLow = Bg, outline = Line, outlineVariant = Line,
        error = Bad, onError = Ink)
    MaterialTheme(colorScheme = scheme,
        shapes = Shapes(extraSmall = RoundedCornerShape(4.dp), small = RoundedCornerShape(6.dp),
                        medium = RoundedCornerShape(8.dp), large = RoundedCornerShape(8.dp)),
        content = content)
}

data class Tab(val route: String, val label: String, val icon: ImageVector)

@Composable
fun AerieApp(activity: MainActivity) {
    val context = androidx.compose.ui.platform.LocalContext.current
    val store = remember { Store(context).also { org.aerieos.app.ui.Schemes.pick(it.scheme); it.scheme = org.aerieos.app.ui.Schemes.current.name
        org.aerieos.app.ui.Schemes.pickMode(it.mode) } }
    var signedIn by remember { mutableStateOf(store.signedIn) }
    // A pairing from before tokens: its kept password traded once
    // for this phone's own token, and forgotten. One whose account asks a
    // second factor, or a dashboard not answering, stays as it was until
    // the next start or a sign-in.
    LaunchedEffect(Unit) {
        for (p in store.pairings.filter { it.token.isBlank() && it.password.isNotBlank() }) {
            try {
                val pin = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { Pins.learn(p.server) }
                // A key nobody has looked at is asked about at a sign-in, and
                // is never sent a password by itself.
                if (Pins.asks(pin, p.pin) != Pins.Ask.NOTHING) continue
                val got = Api.signIn(p.server, p.user, p.password, android.os.Build.MODEL ?: "a phone", "", pin)
                store.traded(p.id, got.token, pin)
            } catch (e: Exception) { /* kept as it was; said by nothing, since nothing changed for the person */ }
        }
    }
    // Which pairing is in front: the screens are keyed by it, so a
    // switch redraws every one of them from the other dashboard.
    var current by remember { mutableStateOf(store.pairing?.id ?: "") }
    val locked by activity.locked
    if (locked && store.lock) {
        AerieTheme {
            Column(Modifier.fillMaxSize().padding(24.dp), verticalArrangement = Arrangement.Center,
                   horizontalAlignment = Alignment.CenterHorizontally) {
                Text("AerieOS", style = MaterialTheme.typography.headlineMedium, color = Ink)
                Spacer(Modifier.height(16.dp))
                Button(onClick = { activity.unlock() }) { Text("Unlock") }
            }
        }
        return
    }
    // Nobody is an administrator until the dashboard says so, and the
    // answer survives a rotation: a user saw the Nodes tab until
    // Home reloaded.
    var isAdmin by rememberSaveable { mutableStateOf(false) }
    // What the account may install: toolchains-write, from the same
    // can the page reads; an administrator until Home has said.
    var mayTools by rememberSaveable { mutableStateOf(false) }
    var waiting by rememberSaveable { mutableStateOf(0) }
    // Another pairing put in front, the store's current one. What the one
    // before said of its account is not this one's: an administrator there
    // may be a user here, so nothing is taken as said until this dashboard
    // has answered, but for what its sign-in just did (`admin`).
    fun front(admin: Boolean = false) {
        val id = store.pairing?.id ?: ""
        if (id == current) return
        isAdmin = admin; mayTools = admin; waiting = 0; current = id
    }
    AerieTheme {
        if (!signedIn) {
            LoginScreen(store) { admin -> front(admin); signedIn = true
                                 Watch.startIfWanted(context); Live.startIfWanted(context) }
            return@AerieTheme
        }
        key(current) {
        // The watch while the app is open: its own clock, on the interval
        // set under More, and nothing in the shade for it. The alarm takes
        // over when the app is not on screen (Watch.startIfWanted).
        val lifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current
        LaunchedEffect(signedIn) {
            lifecycle.repeatOnLifecycle(androidx.lifecycle.Lifecycle.State.STARTED) {
                // On screen is when Android lets the live connection start:
                // it was stopped, or its start was refused, behind.
                Live.startIfWanted(context)
                while (true) {
                    // Every pairing: one whose sign-in is refused is
                    // forgotten by tickAll, and the rest go on.
                    if (store.watch) Watch.tickAll(context, store)
                    if (!store.signedIn) { signedIn = false; return@repeatOnLifecycle }
                    if (store.pairing?.id != current) front()
                    kotlinx.coroutines.delay(store.pollSeconds * 1000L)
                }
            }
        }
        val nav = rememberNavController()
        val tabs = listOf(
            Tab("home", "Spaces", Icons.Filled.Home),
            Tab("approvals", "Approvals", Icons.Filled.Notifications),
            // Named by the dashboard's rail group it is in, as a rail press
            // is (Machines: Nodes and Storage); the screen keeps its page's name.
            Tab("nodes", "Machines", Icons.Filled.Build),
            Tab("more", "More", Icons.Filled.Menu),
        ).filter { it.route != "nodes" || isAdmin }
        // A note opens on its screen, over Home, so Back goes to the list.
        // A project already in front stays as it is, its terminal open: gone
        // to again, it is drawn anew with the terminal closed. Any other
        // screen is opened afresh, so it reads what waits now.
        val asked by activity.asked
        LaunchedEffect(asked) {
            if (asked == Asked()) return@LaunchedEffect
            // The note's own dashboard first. Everything here is keyed by the
            // one in front, so this runs again there and goes to the screen.
            // One that names none is for the store's current: the watch may
            // have forgotten the pairing these screens are still drawn for.
            val its = asked.front(store.pairing?.id ?: current, store.pairings.map { it.id })
            if (its != null && its != current) { store.current = its; front(); return@LaunchedEffect }
            val to = if (its == null) "" else asked.route
            val there = nav.currentBackStackEntry?.takeIf { it.destination.route == "project/{name}" }?.arguments?.getString("name")
            if (to.startsWith("project/")) { if (to != "project/$there") nav.navigate(to) { launchSingleTop = true } }
            else if (to.isNotEmpty()) nav.navigate(to) { popUpTo(to) { inclusive = true } }
            activity.went()
        }
        val entry by nav.currentBackStackEntryAsState()
        val here = entry?.destination?.route ?: "home"
        Scaffold(containerColor = Bg, bottomBar = {
            NavigationBar(containerColor = Panel) {
                for (t in tabs) NavigationBarItem(
                    selected = here.startsWith(t.route),
                    onClick = { nav.navigate(t.route) { launchSingleTop = true; popUpTo("home") } },
                    icon = {
                        // The count of what waits on the person, on the tab
                        // it lives under: the bell's dot, in the shape a phone
                        // has for it.
                        if (t.route == "approvals" && waiting > 0)
                            BadgedBox(badge = { Badge(containerColor = Warn, contentColor = Bg) { Text("$waiting") } }) {
                                Icon(t.icon, contentDescription = t.label) }
                        else Icon(t.icon, contentDescription = t.label)
                    },
                    label = { Text(t.label) },
                    colors = NavigationBarItemDefaults.colors(
                        selectedIconColor = Ink, selectedTextColor = Ink, indicatorColor = AccentDeep,
                        unselectedIconColor = Dim, unselectedTextColor = Dim))
            }
        }) { pad ->
            NavHost(nav, startDestination = "home", modifier = Modifier.padding(pad)) {
                composable("home") { HomeScreen(store, onAdmin = { isAdmin = it }, onWaiting = { waiting = it }, openProject = { nav.navigate("project/$it") },
                                                 onSwitch = { store.current = it; front() }, onTools = { mayTools = it }) }
                composable("project/{name}") { e -> ProjectScreen(store, e.arguments?.getString("name") ?: "") }
                composable("approvals") { ApprovalsScreen(store) }
                composable("nodes") { NodesScreen(store) }
                composable("more") { MoreScreen(store, isAdmin, nav,
                    onSignOut = { store.signOut(); if (!store.signedIn) { Watch.stop(context); Live.stop(context); signedIn = false }
                                  else { front(); Live.startIfWanted(context) } },
                    onSwitch = { store.current = it; front() }) }
                composable("add") { LoginScreen(store, adding = true) { admin -> front(admin)
                                                                         Live.startIfWanted(context); nav.popBackStack() } }
                composable("users") { UsersScreen(store) }
                composable("tools") { ToolsScreen(store, mayTools) }
                composable("profile") { ProfileScreen(store) }
                composable("jobs") { JobsScreen(store) }
                composable("whatsnew") { WhatsNewScreen(store) }
                composable("phone") { PhoneScreen(store) }
            }
        }
        }   // key(current)
    }
}
