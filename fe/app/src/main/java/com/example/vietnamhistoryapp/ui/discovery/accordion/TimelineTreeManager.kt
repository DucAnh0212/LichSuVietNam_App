package com.example.vietnamhistoryapp.ui.discovery.accordion

class TimelineTreeManager {

    val eraList = mutableListOf<TimelineNode.EraNode>()
    val yearMap = mutableMapOf<Int, MutableList<TimelineNode>>()
    val yearDetailMap = mutableMapOf<String, MutableList<TimelineNode>>()

    fun setEras(eras: List<TimelineNode.EraNode>) {
        eraList.clear()
        eraList.addAll(eras)
    }

    fun setYearsForEra(eraId: Int, items: List<TimelineNode>) {
        yearMap[eraId] = items.toMutableList()
    }

    fun setYearDetails(eraId: Int, year: Int, items: List<TimelineNode>) {
        val key = "${eraId}_$year"
        yearDetailMap[key] = items.toMutableList()
    }

    fun buildFlatList(): List<TimelineNode> {
        val result = mutableListOf<TimelineNode>()

        for (era in eraList) {
            result.add(era)
            if (era.isExpanded) {
                val items = yearMap[era.eraId] ?: emptyList()
                for (item in items) {
                    result.add(item)
                    if (item is TimelineNode.YearNode && item.isExpanded) {
                        val key = "${era.eraId}_${item.year}"
                        val details = yearDetailMap[key] ?: emptyList()
                        result.addAll(details)
                    }
                }
            }
        }

        return result
    }

    fun toggleEra(eraId: Int): Boolean {
        val index = eraList.indexOfFirst { it.eraId == eraId }
        if (index != -1) {
            val oldEra = eraList[index]
            val newExpanded = !oldEra.isExpanded
            eraList[index] = oldEra.copy(isExpanded = newExpanded)
            return newExpanded
        }
        return false
    }

    fun toggleYear(eraId: Int, year: Int): Boolean {
        val items = yearMap[eraId] ?: return false
        val index = items.indexOfFirst { it is TimelineNode.YearNode && it.year == year }
        if (index != -1) {
            val oldYear = items[index] as TimelineNode.YearNode
            val newExpanded = !oldYear.isExpanded
            items[index] = oldYear.copy(isExpanded = newExpanded)
            return newExpanded
        }
        return false
    }

    fun collapseYear(eraId: Int, year: Int) {
        val items = yearMap[eraId] ?: return
        val index = items.indexOfFirst { it is TimelineNode.YearNode && it.year == year }
        if (index != -1) {
            val oldYear = items[index] as TimelineNode.YearNode
            items[index] = oldYear.copy(isExpanded = false)
        }
    }

    fun collapseEra(eraId: Int) {
        val index = eraList.indexOfFirst { it.eraId == eraId }
        if (index != -1) {
            val oldEra = eraList[index]
            eraList[index] = oldEra.copy(isExpanded = false)
            yearMap[eraId]?.let { items ->
                val newItems = items.map { item ->
                    if (item is TimelineNode.YearNode) item.copy(isExpanded = false) else item
                }.toMutableList()
                yearMap[eraId] = newItems
            }
        }
    }
}
