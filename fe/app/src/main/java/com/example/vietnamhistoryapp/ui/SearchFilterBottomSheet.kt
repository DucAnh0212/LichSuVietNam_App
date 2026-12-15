package com.example.vietnamhistoryapp.ui

import android.content.Intent
import android.os.Bundle
import android.text.Editable
import android.text.TextWatcher
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.ProgressBar
import android.widget.Toast
import androidx.fragment.app.viewModels
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.RecyclerView
import com.example.vietnamhistoryapp.R
import com.example.vietnamhistoryapp.ui.adapters.SearchEventsAdapter
import com.example.vietnamhistoryapp.ui.viewmodel.EventsViewModel
import com.example.vietnamhistoryapp.ui.viewmodel.SearchUiState
import com.google.android.material.bottomsheet.BottomSheetDialogFragment
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.launch

class SearchFilterBottomSheet : BottomSheetDialogFragment() {

    private val viewModel: EventsViewModel by viewModels()
    private lateinit var searchAdapter: SearchEventsAdapter

    private lateinit var etSearchQuery: EditText
    private lateinit var etFromYear: EditText
    private lateinit var etToYear: EditText
    private lateinit var progressBarSearch: ProgressBar
    private lateinit var rvSearchResults: RecyclerView

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View? {
        return inflater.inflate(R.layout.fragment_search_filter, container, false)
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        etSearchQuery = view.findViewById(R.id.etSearchQuery)
        etFromYear = view.findViewById(R.id.etFromYear)
        etToYear = view.findViewById(R.id.etToYear)
        progressBarSearch = view.findViewById(R.id.progressBarSearch)
        rvSearchResults = view.findViewById(R.id.rvSearchResults)

        setupRecyclerView()
        setupTextListeners()
        observeViewModel()

        // Initial search to populate
        triggerSearch()
    }

    private fun setupRecyclerView() {
        searchAdapter = SearchEventsAdapter { item ->
            dismiss()
            val intent = Intent(requireContext(), EventDetailActivity::class.java).apply {
                putExtra("EXTRA_EVENT_ID", item.id)
            }
            startActivity(intent)
        }
        rvSearchResults.adapter = searchAdapter
    }

    private fun setupTextListeners() {
        val watcher = object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {
                triggerSearch()
            }
            override fun afterTextChanged(s: Editable?) {}
        }

        etSearchQuery.addTextChangedListener(watcher)
        etFromYear.addTextChangedListener(watcher)
        etToYear.addTextChangedListener(watcher)
    }

    private fun triggerSearch() {
        val query = etSearchQuery.text.toString()
        val fromYear = etFromYear.text.toString().toIntOrNull()
        val toYear = etToYear.text.toString().toIntOrNull()

        viewModel.searchEventsWithDebounce(
            query = query,
            fromYear = fromYear,
            toYear = toYear,
            debounceMs = 400L
        )
    }

    private fun observeViewModel() {
        lifecycleScope.launchWhenStarted {
            viewModel.searchUiState.collectLatest { state ->
                when (state) {
                    is SearchUiState.Idle -> {
                        progressBarSearch.visibility = View.GONE
                    }
                    is SearchUiState.Loading -> {
                        progressBarSearch.visibility = View.VISIBLE
                    }
                    is SearchUiState.Success -> {
                        progressBarSearch.visibility = View.GONE
                        searchAdapter.submitList(state.items)
                    }
                    is SearchUiState.Error -> {
                        progressBarSearch.visibility = View.GONE
                        Toast.makeText(requireContext(), state.message, Toast.LENGTH_SHORT).show()
                    }
                }
            }
        }
    }
}
