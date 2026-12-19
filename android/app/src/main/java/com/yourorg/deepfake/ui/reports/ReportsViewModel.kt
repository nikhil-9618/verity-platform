package com.yourorg.deepfake.ui.reports

import android.net.Uri
import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yourorg.deepfake.data.api.ApiException
import com.yourorg.deepfake.data.api.ReportSnapshotDto
import com.yourorg.deepfake.data.api.ReportSummaryDto
import com.yourorg.deepfake.data.repository.ReportRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.io.File
import javax.inject.Inject

data class ReportsUiState(
    val loading: Boolean = true,
    val reports: List<ReportSummaryDto> = emptyList(),
    val listError: String? = null,
    val openReportId: String? = null,
    val reportLoading: Boolean = false,
    val reportError: String? = null,
    val selected: ReportSnapshotDto? = null,
    val shareBusy: Boolean = false,
    val shareError: String? = null,
    val shareUri: Uri? = null,
)

@HiltViewModel
class ReportsViewModel @Inject constructor(
    savedStateHandle: SavedStateHandle,
    private val repository: ReportRepository,
) : ViewModel() {

    private val _state = MutableStateFlow(ReportsUiState())
    val state: StateFlow<ReportsUiState> = _state.asStateFlow()
    private val initialReportId: String = savedStateHandle.get<String>("reportId").orEmpty()
    private var lastExport: File? = null

    init {
        loadReports()
        if (initialReportId.isNotBlank()) openReport(initialReportId)
    }

    fun loadReports() {
        viewModelScope.launch {
            _state.update { it.copy(loading = true, listError = null) }
            try {
                val reports = repository.listReports(limit = 50)
                _state.update { it.copy(loading = false, reports = reports) }
            } catch (e: ApiException) {
                _state.update { it.copy(loading = false, listError = e.message) }
            } catch (e: Exception) {
                _state.update { it.copy(loading = false, listError = e.message ?: "Reports could not be loaded.") }
            }
        }
    }

    fun openReport(reportId: String) {
        viewModelScope.launch {
            _state.update {
                it.copy(
                    openReportId = reportId,
                    reportLoading = true,
                    reportError = null,
                    selected = null,
                    shareError = null,
                    shareUri = null,
                )
            }
            try {
                val report = repository.getReport(reportId)
                _state.update { it.copy(reportLoading = false, selected = report) }
            } catch (e: ApiException) {
                _state.update { it.copy(reportLoading = false, reportError = e.message) }
            } catch (e: Exception) {
                _state.update { it.copy(reportLoading = false, reportError = e.message ?: "The report could not be loaded.") }
            }
        }
    }

    fun retryOpenReport() {
        _state.value.openReportId?.takeIf { it.isNotBlank() }?.let { openReport(it) }
    }

    fun closeReport() {
        _state.update { it.copy(selected = null, openReportId = null, reportError = null, reportLoading = false, shareError = null) }
        loadReports()
    }

    fun sharePdf() {
        val reportId = _state.value.selected?.reportId ?: _state.value.openReportId ?: return
        if (_state.value.shareBusy) return
        _state.update { it.copy(shareBusy = true, shareError = null, shareUri = null) }
        viewModelScope.launch {
            try {
                val file = repository.downloadPdf(reportId)
                val previous = lastExport
                lastExport = file
                if (previous != null && previous.absolutePath != file.absolutePath) repository.cleanupExport(previous)
                _state.update { it.copy(shareBusy = false, shareUri = repository.shareableUri(file)) }
            } catch (e: ApiException) {
                _state.update { it.copy(shareBusy = false, shareError = e.message) }
            } catch (e: Exception) {
                _state.update { it.copy(shareBusy = false, shareError = e.message ?: "The PDF could not be downloaded.") }
            }
        }
    }

    fun onShareLaunched() = _state.update { it.copy(shareUri = null) }

    fun onShareFailed(message: String) = _state.update { it.copy(shareUri = null, shareError = message) }

    override fun onCleared() {
        repository.cleanupExport(lastExport)
        lastExport = null
        super.onCleared()
    }
}
