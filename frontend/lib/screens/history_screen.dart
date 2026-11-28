import 'dart:convert';

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../services/api_client.dart';
import '../widgets/expandable_history_entry.dart';
import '../widgets/history_dashboard_cards.dart';
import '../widgets/interruption_success_card.dart';
import '../widgets/loop_path_chart.dart';
import '../widgets/weekly_scorecard.dart';

Future<void> showJourneyExportDialog(BuildContext context) async {
  final bundle = await ApiClient.exportJourney();
  if (!context.mounted) return;
  final prettyJson = const JsonEncoder.withIndent('  ').convert(bundle);
  final insight = bundle['insight'] as Map<String, dynamic>? ?? {};
  final topLoop = insight['top_loop'] ?? 'None';
  final streak = insight['streak'] ?? 0;

  showDialog(
    context: context,
    builder: (dialogContext) {
      return AlertDialog(
        title: const Text('Export & Share Progress'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Shareable Summary: Top Loop: $topLoop • Streak: $streak days',
                style: const TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                  color: Color(0xFF5B9B96),
                ),
              ),
              const SizedBox(height: 12),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: Colors.grey.shade100,
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Text(
                  prettyJson.length > 400
                      ? '${prettyJson.substring(0, 400)}...'
                      : prettyJson,
                  style: const TextStyle(
                    fontFamily: 'monospace',
                    fontSize: 11,
                  ),
                ),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext),
            child: const Text('Close'),
          ),
          ElevatedButton.icon(
            onPressed: () async {
              final messenger = ScaffoldMessenger.of(context);
              await Clipboard.setData(ClipboardData(text: prettyJson));
              if (dialogContext.mounted) Navigator.pop(dialogContext);
              messenger.showSnackBar(
                const SnackBar(
                  content: Text('Journey export copied to clipboard!'),
                ),
              );
            },
            icon: const Icon(Icons.copy, size: 16),
            label: const Text('Copy JSON'),
          ),
        ],
      );
    },
  );
}

class HistoryScreen extends StatefulWidget {
  final bool showAppBar;

  const HistoryScreen({super.key, this.showAppBar = true});

  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends State<HistoryScreen> {
  late Future<List<dynamic>> _historyFuture;
  late Future<Map<String, dynamic>> _insightFuture;
  late Future<Map<String, dynamic>> _statsFuture;
  late Future<Map<String, dynamic>> _loopPathFuture;
  late Future<List<Map<String, dynamic>>> _weeklyComparisonFuture;
  late Future<Map<String, dynamic>> _weeklyNarrativeFuture;

  @override
  void initState() {
    super.initState();
    _historyFuture = ApiClient.fetchHistory();
    _insightFuture = ApiClient.fetchInsight();
    _statsFuture = ApiClient.fetchStats();
    _loopPathFuture = ApiClient.getLoopPath(days: 30);
    _weeklyComparisonFuture = Future.wait([
      _fetchCurrentWeekSummary(),
      _fetchPreviousWeekSummary(),
    ]);
    _weeklyNarrativeFuture = ApiClient.getWeeklyNarrative();
  }

  void _refreshHistory() {
    setState(() {
      _historyFuture = ApiClient.fetchHistory();
      _insightFuture = ApiClient.fetchInsight();
      _statsFuture = ApiClient.fetchStats();
      _loopPathFuture = ApiClient.getLoopPath(days: 30);
      _weeklyComparisonFuture = Future.wait([
        _fetchCurrentWeekSummary(),
        _fetchPreviousWeekSummary(),
      ]);
      _weeklyNarrativeFuture = ApiClient.getWeeklyNarrative();
    });
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: widget.showAppBar
          ? AppBar(
              title: const Text('Journey Dashboard'),
              actions: [
                IconButton(
                  icon: const Icon(Icons.ios_share),
                  tooltip: 'Export Journey',
                  onPressed: () => showJourneyExportDialog(context),
                ),
              ],
            )
          : null,
      body: FutureBuilder<List<dynamic>>(
        future: _historyFuture,
        builder: (context, snapshot) {
          if (snapshot.connectionState == ConnectionState.waiting) {
            return const Center(child: CircularProgressIndicator());
          }
          if (snapshot.hasError) {
            return _buildErrorState('Could not load your journey. Pull to refresh.');
          }
          if (!snapshot.hasData || snapshot.data!.isEmpty) {
            return Center(
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Icon(Icons.auto_graph_outlined, size: 64, color: Colors.grey[300]),
                  const SizedBox(height: 16),
                  Text(
                    'No entries yet',
                    style: TextStyle(
                      fontSize: 18,
                      fontWeight: FontWeight.w600,
                      color: Colors.grey[600],
                    ),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    'Journal your first entry to see your dashboard',
                    style: TextStyle(fontSize: 14, color: Colors.grey[400]),
                  ),
                ],
              ),
            );
          }

          final data = snapshot.data!;

          final int totalEntries = data.length;
          final int loopsBroken =
              data.where((item) => item['was_successful'] == true).length;
          final double avgConfidence = data.isNotEmpty
              ? data
                      .map((e) => (e['confidence'] as num).toDouble())
                      .reduce((a, b) => a + b) /
                  data.length
              : 0.0;

          return RefreshIndicator(
            onRefresh: () async {
              setState(() {
                _historyFuture = ApiClient.fetchHistory(useCache: false);
                _insightFuture = ApiClient.fetchInsight();
                _statsFuture = ApiClient.fetchStats();
                _loopPathFuture = ApiClient.getLoopPath(days: 30);
                _weeklyComparisonFuture = Future.wait([
                  _fetchCurrentWeekSummary(),
                  _fetchPreviousWeekSummary(),
                ]);
              });
              await _historyFuture;
            },
            child: SingleChildScrollView(
              child: Column(
                children: [
                Padding(
                padding: const EdgeInsets.fromLTRB(16, 20, 16, 24),
                child: Row(
                  children: [
                    HistoryStatCard(
                      label: 'Entries',
                      value: totalEntries.toString(),
                      color: const Color(0xFF5B9B96),
                    ),
                    const SizedBox(width: 12),
                    HistoryStatCard(
                      label: 'Loops Broken',
                      value: loopsBroken.toString(),
                      color: const Color(0xFFD89E6F),
                    ),
                    const SizedBox(width: 12),
                    HistoryStatCard(
                      label: 'Avg Focus',
                      value: '${(avgConfidence * 100).toStringAsFixed(0)}%',
                      color: const Color(0xFF8B7355),
                    ),
                  ],
                ),
              ),
              InterruptionSuccessCard(historyEntries: data),
              // Weekly Scorecard
              FutureBuilder<Map<String, dynamic>>(
                future: _insightFuture,
                builder: (context, snapshot) {
                  if (!snapshot.hasData) return const SizedBox.shrink();
                  final weeklyActivity =
                      snapshot.data!['weekly_activity'] as List? ?? [];
                  final streak =
                      (snapshot.data!['streak'] as num?)?.toInt() ?? 0;
                  final daysPracticed =
                      (snapshot.data!['days_practiced_this_week'] as num?)?.toInt() ?? 0;
                  if (weeklyActivity.isEmpty) return const SizedBox.shrink();
                  return HistoryWeeklyActivityCard(
                    weeklyActivity: weeklyActivity,
                    streak: streak,
                    daysPracticedThisWeek: daysPracticed,
                  );
                },
              ),
              // Weekly Coaching Narrative
              FutureBuilder<Map<String, dynamic>>(
                future: _weeklyNarrativeFuture,
                builder: (context, snapshot) {
                  if (!snapshot.hasData || snapshot.data!.isEmpty) {
                    return const SizedBox.shrink();
                  }
                  final narrative =
                      snapshot.data!['narrative'] as String? ?? '';
                  if (narrative.isEmpty) return const SizedBox.shrink();
                  return Padding(
                    padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                    child: Container(
                      width: double.infinity,
                      padding: const EdgeInsets.all(16),
                      decoration: BoxDecoration(
                        color: const Color(0xFFFAF8F6),
                        borderRadius: BorderRadius.circular(16),
                        border: Border.all(color: const Color(0xFFE0D5CC)),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Text(
                            'Weekly Pattern Narrative',
                            style: TextStyle(
                              fontSize: 13,
                              fontWeight: FontWeight.w700,
                              color: Color(0xFF5B9B96),
                            ),
                          ),
                          const SizedBox(height: 6),
                          Text(
                            narrative,
                            style: TextStyle(
                              fontSize: 13,
                              color: Colors.grey[800],
                              height: 1.5,
                            ),
                          ),
                        ],
                      ),
                    ),
                  );
                },
              ),
              // Weekly Comparison
              FutureBuilder<List<Map<String, dynamic>>>(
                future: _weeklyComparisonFuture,
                builder: (context, snapshot) {
                  if (!snapshot.hasData) return const SizedBox.shrink();
                  final current = snapshot.data![0];
                  final previous = snapshot.data![1];
                  if (current.isEmpty && previous.isEmpty) {
                    return const SizedBox.shrink();
                  }
                  return Padding(
                    padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Weekly Comparison',
                          style: TextStyle(
                            fontSize: 14,
                            fontWeight: FontWeight.w600,
                            color: Colors.grey[800],
                          ),
                        ),
                        const SizedBox(height: 8),
                        WeeklyScorecard(
                          currentWeek: current,
                          previousWeek: previous,
                        ),
                      ],
                    ),
                  );
                },
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                child: Align(
                  alignment: Alignment.centerLeft,
                  child: Text(
                    'Emotional Composition',
                    style: TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.w600,
                      color: Colors.grey[800],
                      letterSpacing: -0.2,
                    ),
                  ),
                ),
              ),
              FutureBuilder<Map<String, dynamic>>(
                future: _statsFuture,
                builder: (context, snapshot) {
                  if (!snapshot.hasData || snapshot.data!.isEmpty) {
                    return const SizedBox.shrink();
                  }
                  return HistoryEmotionalCompositionChart(
                    data: snapshot.data!.map((key, value) =>
                        MapEntry(key, (value as num).toDouble())),
                  );
                },
              ),
              const Padding(
                padding: EdgeInsets.symmetric(horizontal: 16.0),
                child: Align(
                  alignment: Alignment.centerLeft,
                  child: Text(
                    'Confidence Trend',
                    style: TextStyle(fontWeight: FontWeight.bold),
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 24),
                child: Container(
                  height: 150,
                  padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 10),
                  decoration: BoxDecoration(
                    color: Colors.white,
                    borderRadius: BorderRadius.circular(16),
                    boxShadow: [
                      BoxShadow(
                        color: Colors.black.withValues(alpha: 0.04),
                        blurRadius: 8,
                        offset: const Offset(0, 2),
                      ),
                    ],
                  ),
                  child: LineChart(
                    LineChartData(
                      gridData: const FlGridData(show: false),
                      titlesData: const FlTitlesData(show: false),
                      borderData: FlBorderData(show: false),
                      lineBarsData: [
                        LineChartBarData(
                          spots: data
                              .asMap()
                              .entries
                              .map(
                                (e) => FlSpot(
                                  e.key.toDouble(),
                                  (e.value['confidence'] as num?)?.toDouble() ??
                                      0.0,
                                ),
                              )
                              .toList(),
                          isCurved: true,
                          color: const Color(0xFF5B9B96),
                          barWidth: 2.5,
                          dotData: const FlDotData(show: false),
                          belowBarData: BarAreaData(
                            show: true,
                            color: const Color(0xFF5B9B96).withValues(alpha: 0.08),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                child: Align(
                  alignment: Alignment.centerLeft,
                  child: Text(
                    'Recent Entries',
                    style: TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.w600,
                      color: Colors.grey[800],
                      letterSpacing: -0.2,
                    ),
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 16),
                child: ListView.builder(
                  shrinkWrap: true,
                  physics: const NeverScrollableScrollPhysics(),
                  itemCount: data.length,
                  itemBuilder: (context, index) {
                    return ExpandableHistoryEntry(
                      item: data[index],
                      onExpanded: () {},
                    );
                  },
                ),
              ),
              // Loop Path Section
              const SizedBox(height: 16),
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 16, 16, 16),
                child: Align(
                  alignment: Alignment.centerLeft,
                  child: Text(
                    'Your Loop Pattern',
                    style: TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.w600,
                      color: Colors.grey[800],
                      letterSpacing: -0.2,
                    ),
                  ),
                ),
              ),
              FutureBuilder<Map<String, dynamic>>(
                future: _loopPathFuture,
                builder: (context, snapshot) {
                  if (snapshot.connectionState == ConnectionState.waiting) {
                    return const Padding(
                      padding: EdgeInsets.all(16.0),
                      child: CircularProgressIndicator(),
                    );
                  }

                  if (!snapshot.hasData) {
                    return const SizedBox.shrink();
                  }

                  final pathData = snapshot.data!;
                  final path = pathData['path'] as List? ?? [];
                  final analysis = pathData['analysis'] as Map? ?? {};

                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      LoopPathChart(
                        path: path,
                        mostCommonEntry: analysis['most_common_entry'] as String?,
                      ),
                      if (analysis['most_common_entry'] != null &&
                          analysis['cycle_length_hours'] != null)
                        Padding(
                          padding: const EdgeInsets.all(16.0),
                          child: Text(
                            'Most common entry: ${analysis['most_common_entry']} (repeats every ${analysis['cycle_length_hours']}h)',
                            style: const TextStyle(fontSize: 12, color: Colors.grey),
                          ),
                        ),
                    ],
                  );
                },
              ),
              Padding(
                padding: const EdgeInsets.all(24),
                child: OutlinedButton.icon(
                  onPressed: () => _resetData(context),
                  icon: const Icon(Icons.delete_sweep),
                  label: const Text('Reset Journey Data'),
                  style: OutlinedButton.styleFrom(
                    foregroundColor: const Color(0xFFC16B4B),
                    side: const BorderSide(
                      color: Color(0xFFC16B4B),
                      width: 1.5,
                    ),
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(12),
                    ),
                    padding: const EdgeInsets.symmetric(
                      horizontal: 20,
                      vertical: 12,
                    ),
                  ),
                ),
              ),
              ],
              ),
            ),
          );
        },
      ),
    );
  }

  String _formatDate(DateTime d) =>
      '${d.year}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

  Future<Map<String, dynamic>> _fetchCurrentWeekSummary() {
    final now = DateTime.now();
    final monday = now.subtract(Duration(days: now.weekday - 1));
    final weekStart = _formatDate(DateTime(monday.year, monday.month, monday.day));
    return ApiClient.getWeeklySummary(weekStart);
  }

  Future<Map<String, dynamic>> _fetchPreviousWeekSummary() {
    final now = DateTime.now();
    final monday = now.subtract(Duration(days: now.weekday - 1));
    final prevMonday = monday.subtract(const Duration(days: 7));
    final weekStart = _formatDate(DateTime(prevMonday.year, prevMonday.month, prevMonday.day));
    return ApiClient.getWeeklySummary(weekStart);
  }

  Future<void> _resetData(BuildContext context) async {
    final confirm = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Reset All Data?'),
        content: const Text(
          'This will permanently delete your history and broken loops. '
          'This cannot be undone.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text(
              'Reset',
              style: TextStyle(color: Colors.red),
            ),
          ),
        ],
      ),
    );

    if (confirm == true) {
      try {
        final success = await ApiClient.resetData();
        if (context.mounted) {
          if (success) {
            _refreshHistory();
            ScaffoldMessenger.of(context).showSnackBar(
              const SnackBar(content: Text('Database Wiped')),
            );
          }
        }
      } catch (e) {
        debugPrint('Reset error: $e');
        if (context.mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('Reset failed. Please try again.')),
          );
        }
      }
    }
  }

  Widget _buildErrorState(String message) {
    return Center(
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          const Icon(Icons.wifi_off_outlined, size: 48, color: Colors.grey),
          const SizedBox(height: 16),
          Text(
            message,
            textAlign: TextAlign.center,
            style: TextStyle(color: Colors.grey[600]),
          ),
        ],
      ),
    );
  }
}

