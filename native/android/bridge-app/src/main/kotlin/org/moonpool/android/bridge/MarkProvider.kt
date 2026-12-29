package org.moonpool.android.bridge

import android.content.ContentProvider
import android.content.ContentValues
import android.net.Uri
import android.os.ParcelFileDescriptor
import java.io.File

/** T51: files of the host app at `content:` addresses, closed to other apps. A Portal must not get them either. */
internal class MarkProvider : ContentProvider() {
    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor =
        ParcelFileDescriptor.open(File(directory(checkNotNull(context).filesDir), checkNotNull(uri.lastPathSegment)), ParcelFileDescriptor.MODE_READ_ONLY)

    override fun getType(uri: Uri) = when (uri.lastPathSegment?.substringAfterLast('.')) {
        "svg" -> "image/svg+xml"
        "js" -> "text/javascript"
        "css" -> "text/css"
        else -> "application/json"
    }

    override fun onCreate() = true
    override fun query(uri: Uri, columns: Array<String>?, where: String?, values: Array<String>?, order: String?) = null
    override fun insert(uri: Uri, values: ContentValues?) = null
    override fun update(uri: Uri, values: ContentValues?, where: String?, arguments: Array<String>?) = 0
    override fun delete(uri: Uri, where: String?, arguments: Array<String>?) = 0

    companion object {
        const val AUTHORITY = "org.moonpool.android.bridge.marks"

        fun directory(files: File) = File(files, "t51")
    }
}
