package com.example.vietnamhistoryapp.ui.discovery.accordion

sealed class TimelineNode {
    abstract val id: String

    data class EraNode(
        val eraId: Int,
        val title: String,
        val yearRange: String,
        val summary: String,
        val eventCount: Int,
        val readCount: Int = 0,
        val isExpanded: Boolean = false
    ) : TimelineNode() {
        override val id: String = "ERA_$eraId"
    }

    data class YearNode(
        val parentEraId: Int,
        val year: Int,
        val eventCount: Int,
        val subtitle: String? = null,
        val isExpanded: Boolean = false
    ) : TimelineNode() {
        override val id: String = "YEAR_${parentEraId}_$year"
    }

    data class MonthHeaderNode(
        val parentEraId: Int,
        val parentYear: Int,
        val monthNumber: Int?,
        val label: String
    ) : TimelineNode() {
        override val id: String = "MONTH_${parentEraId}_${parentYear}_${monthNumber ?: label}"
    }

    data class EventNode(
        val parentEraId: Int,
        val parentYear: Int,
        val monthNumber: Int?,
        val eventId: Int,
        val title: String,
        val formattedDate: String,
        val summary: String,
        val thumbnailUrl: String?,
        val isCompleted: Boolean = false,
        val isDirectUnderEra: Boolean = false
    ) : TimelineNode() {
        override val id: String = "EVENT_$eventId"
    }
}
