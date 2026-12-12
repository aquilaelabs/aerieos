// What the app holds a file from the dashboard to before it lands on the
// phone or goes to the installer. The dashboard names the file and serves
// its bytes, and neither is taken on its word: a name is one part of a path
// inside the app's own cache and nothing else, and an archive handed to
// Android's installer is this very app's, by its package and its signer.
package org.aerieos.app

import android.content.Context
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.os.Build
import java.io.File
import java.security.MessageDigest

/** A name from the dashboard as one part of a path: letters, digits, dots,
 *  underscores and hyphens, the rest an underscore each, its last eighty
 *  characters; never empty and never a name made of dots alone, which would
 *  be the folder itself or the one above it. */
fun safeName(s: String): String {
    val name = s.replace(Regex("[^A-Za-z0-9._-]"), "_").takeLast(80)
    return if (name.all { it == '.' }) "file" else name
}

/** The certificates an app or an archive is signed by, each as the sha256
 *  of its bytes; empty where Android hands none. */
private fun signers(info: PackageInfo): Set<String> {
    val certs = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
        info.signingInfo?.let { if (it.hasMultipleSigners()) it.apkContentsSigners else it.signingCertificateHistory }
    } else {
        @Suppress("DEPRECATION") info.signatures
    }
    return (certs ?: emptyArray()).map { c ->
        MessageDigest.getInstance("SHA-256").digest(c.toByteArray()).joinToString("") { "%02x".format(it) }
    }.toSet()
}

/** Why the archive at `file` is not a build of this very app, or "": its
 *  package is this app's and, where Android reads its signer, that signer is
 *  one this app is signed by. Where Android reads none from an archive, the
 *  installer's own rule stands: it takes no update of an installed package
 *  from another signer. */
fun notThisApp(context: Context, file: File): String {
    val pm = context.packageManager
    @Suppress("DEPRECATION")
    val flags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) PackageManager.GET_SIGNING_CERTIFICATES
                else PackageManager.GET_SIGNATURES
    @Suppress("DEPRECATION")
    val theirs = pm.getPackageArchiveInfo(file.path, flags)
        ?: return "the download is not an app Android can read; not installed"
    if (theirs.packageName != context.packageName) return "the download is another app, not this one; not installed"
    @Suppress("DEPRECATION")
    val mine = signers(pm.getPackageInfo(context.packageName, flags))
    val signed = signers(theirs)
    if (signed.isNotEmpty() && mine.isNotEmpty() && signed.intersect(mine).isEmpty())
        return "the download is not signed by this app's signer; not installed"
    return ""
}
