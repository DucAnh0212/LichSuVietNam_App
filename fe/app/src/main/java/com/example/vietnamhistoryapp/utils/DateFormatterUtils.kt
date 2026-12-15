package com.example.vietnamhistoryapp.utils

import kotlin.math.abs

object DateFormatterUtils {

    fun formatYear(year: Int?): String {
        if (year == null) return "Chưa rõ"
        return if (year < 0) "${abs(year)} TCN" else "$year"
    }

    fun formatDate(day: Int?, month: Int?, year: Int?): String {
        val yearStr = formatYear(year)
        val validDay = if (day != null && day > 0) String.format("%02d", day) else null
        val validMonth = if (month != null && month > 0) String.format("%02d", month) else null

        return when {
            validDay != null && validMonth != null -> "$validDay/$validMonth/$yearStr"
            validMonth != null -> "$validMonth/$yearStr"
            else -> yearStr
        }
    }
}
