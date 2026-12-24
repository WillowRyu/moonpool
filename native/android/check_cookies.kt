package org.moonpool.android.bridge

import java.io.File
import org.json.JSONArray
import org.moonpool.android.http.PublicSuffixList

/** For check_cookies.py: reads the cases from standard input and prints what the jar did with them. */
fun main(args: Array<String>) {
    val publicSuffixes = lazy { PublicSuffixList.of(File(args[0]).readBytes()) }
    println(CookieReplay.run(publicSuffixes, JSONArray(System.`in`.readBytes().decodeToString())))
}
