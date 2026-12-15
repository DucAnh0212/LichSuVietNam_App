package com.example.vietnamhistoryapp.ui.viewmodel

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.example.vietnamhistoryapp.data.api.RetrofitClient
import com.example.vietnamhistoryapp.data.model.SearchEventItemDto
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

sealed class SearchUiState {
    object Idle : SearchUiState()
    object Loading : SearchUiState()
    data class Success(val items: List<SearchEventItemDto>) : SearchUiState()
    data class Error(val message: String) : SearchUiState()
}

class EventsViewModel : ViewModel() {

    private val _searchUiState = MutableStateFlow<SearchUiState>(SearchUiState.Idle)
    val searchUiState: StateFlow<SearchUiState> = _searchUiState.asStateFlow()

    private var searchJob: Job? = null

    fun searchEventsWithDebounce(
        query: String?,
        eraId: Int? = null,
        fromYear: Int? = null,
        toYear: Int? = null,
        debounceMs: Long = 400L
    ) {
        searchJob?.cancel()
        searchJob = viewModelScope.launch {
            delay(debounceMs)
            _searchUiState.value = SearchUiState.Loading
            try {
                val items = RetrofitClient.instance.searchEvents(
                    query = if (query.isNullOrBlank()) null else query.trim(),
                    eraId = eraId,
                    fromYear = fromYear,
                    toYear = toYear,
                    limit = 30
                )
                _searchUiState.value = SearchUiState.Success(items)
            } catch (e: Exception) {
                _searchUiState.value = SearchUiState.Error(e.localizedMessage ?: "Lỗi kết nối máy chủ")
            }
        }
    }
}
