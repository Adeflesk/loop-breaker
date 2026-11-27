import 'package:flutter/material.dart';

import '../screens/environment_screen.dart';

class AiInsightCard extends StatelessWidget {
  final Map<String, dynamic> insightData;
  final String riskLevel;
  final String activationCue;

  const AiInsightCard({
    super.key,
    required this.insightData,
    required this.riskLevel,
    required this.activationCue,
  });

  @override
  Widget build(BuildContext context) {
    final String message = insightData['message'] ?? '';
    final double? successRate = insightData['success_rate']?.toDouble();
    final String? trend = insightData['trend'];
    final int? streak = insightData['streak'];
    final int? practiceStreak =
        (insightData['practice_streak'] as num?)?.toInt();
    final String? missingNeed = insightData['missing_need'];
    final String? valuesNudge = insightData['values_nudge'];
    final String? peakTimeWindow = insightData['peak_time_window'];
    final String? preLoopSignal = insightData['pre_loop_signal'];
    final bool envAuditPrompt = insightData['environment_audit_prompt'] == true;
    final String? topLoop = insightData['top_loop'];

    return Card(
      elevation: 0,
      color: Colors.deepPurple.shade50.withValues(alpha: 0.6),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: BorderSide(color: Colors.deepPurple.shade100),
      ),
      child: Padding(
        padding: const EdgeInsets.all(16.0),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.auto_awesome, color: Colors.deepPurple, size: 20),
                const SizedBox(width: 8),
                Text(
                  'AI Insight',
                  style: TextStyle(
                    fontWeight: FontWeight.bold,
                    color: Colors.deepPurple.shade900,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Text(
              message,
              style: const TextStyle(fontSize: 14, color: Colors.black87),
            ),
            const SizedBox(height: 10),
            Row(
              children: [
                Icon(
                  riskLevel == 'High'
                      ? Icons.warning_amber_rounded
                      : Icons.check_circle_outline,
                  color: riskLevel == 'High' ? Colors.orange : Colors.green,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    activationCue,
                    style: const TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
              ],
            ),
            if (trend != null && trend != 'unknown') ...[
              const SizedBox(height: 8),
              Row(
                children: [
                  Icon(
                    trend == 'improving'
                        ? Icons.trending_up
                        : trend == 'declining'
                            ? Icons.trending_down
                            : Icons.trending_flat,
                    color: trend == 'improving'
                        ? Colors.green
                        : trend == 'declining'
                            ? Colors.orange
                            : Colors.grey,
                    size: 16,
                  ),
                  const SizedBox(width: 6),
                  Text(
                    'Recovery Trend: ${trend[0].toUpperCase()}${trend.substring(1)}',
                    style: const TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                ],
              ),
            ],
            if (streak != null && streak > 0) ...[
              const SizedBox(height: 6),
              Row(
                children: [
                  const Icon(Icons.local_fire_department,
                      color: Colors.orange, size: 16),
                  const SizedBox(width: 6),
                  Text(
                    'Streak: $streak day${streak > 1 ? "s" : ""}',
                    style: const TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                ],
              ),
            ],
            if (practiceStreak != null && practiceStreak > 0) ...[
              const SizedBox(height: 6),
              Row(
                children: [
                  const Icon(Icons.self_improvement,
                      color: Color(0xFF5B9B96), size: 16),
                  const SizedBox(width: 6),
                  Text(
                    'Practice Streak: $practiceStreak day${practiceStreak > 1 ? "s" : ""}',
                    style: const TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                ],
              ),
            ],
            if (missingNeed != null && missingNeed.isNotEmpty) ...[
              const SizedBox(height: 6),
              Row(
                children: [
                  const Icon(Icons.monitor_heart_outlined,
                      color: Color(0xFF5B9B96), size: 16),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      missingNeed == 'low_sleep'
                          ? 'Body-Brain Correlate: Low sleep linked to higher loop risk'
                          : missingNeed == 'high_stress'
                              ? 'Body-Brain Correlate: Elevated baseline stress'
                              : 'Body-Brain Correlate: Unmet $missingNeed',
                      style: const TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w500,
                      ),
                    ),
                  ),
                ],
              ),
            ],
            if (valuesNudge != null && valuesNudge.isNotEmpty) ...[
              const SizedBox(height: 6),
              Row(
                children: [
                  const Icon(Icons.compass_calibration_outlined,
                      color: Color(0xFFD89E6F), size: 16),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      valuesNudge,
                      style: const TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w500,
                      ),
                    ),
                  ),
                ],
              ),
            ],
            if (peakTimeWindow != null && peakTimeWindow.isNotEmpty) ...[
              const SizedBox(height: 6),
              Row(
                children: [
                  const Icon(Icons.schedule_outlined,
                      color: Colors.deepPurple, size: 16),
                  const SizedBox(width: 6),
                  Text(
                    'Peak Loop Window: ${peakTimeWindow.replaceAll("_", " ")}',
                    style: const TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                ],
              ),
            ],
            if (preLoopSignal != null && preLoopSignal.isNotEmpty) ...[
              const SizedBox(height: 6),
              Row(
                children: [
                  const Icon(Icons.radar_outlined,
                      color: Colors.deepOrange, size: 16),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      'Early Pre-Loop Signal: $preLoopSignal',
                      style: const TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w500,
                      ),
                    ),
                  ),
                ],
              ),
            ],
            if (envAuditPrompt) ...[
              const SizedBox(height: 10),
              ActionChip(
                avatar: const Icon(
                  Icons.tune,
                  size: 16,
                  color: Color(0xFF5B9B96),
                ),
                label: const Text(
                  'Audit Environment Friction',
                  style: TextStyle(fontSize: 12),
                ),
                onPressed: () {
                  Navigator.push(
                    context,
                    MaterialPageRoute(
                      builder: (_) => EnvironmentScreen(
                        initialLoop: topLoop != 'None'
                            ? topLoop
                            : 'Procrastination',
                      ),
                    ),
                  );
                },
              ),
            ],
            if (successRate != null) ...[
              const SizedBox(height: 12),
              LinearProgressIndicator(
                value: successRate / 100,
                backgroundColor: Colors.white,
                color: Colors.green.shade400,
                borderRadius: BorderRadius.circular(10),
              ),
              const SizedBox(height: 4),
              Text(
                'Resilience Score: ${successRate.toStringAsFixed(0)}%',
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                  color: Colors.green.shade700,
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
