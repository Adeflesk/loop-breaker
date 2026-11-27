import 'package:flutter/material.dart';

import '../services/api_client.dart';
import '../services/goal_service.dart';

void showHaltCheckInDialog({
  required BuildContext context,
  required Map<String, dynamic> data,
  required VoidCallback onContinueToIntervention,
  required void Function(Map<String, bool> needsPayload) onCheckedNeeds,
}) {
  final List<Map<String, dynamic>> needs = [
    {'icon': Icons.water_drop, 'label': 'Hydration (Water)', 'checked': false},
    {'icon': Icons.restaurant, 'label': 'Fuel (Food)', 'checked': false},
    {'icon': Icons.bed, 'label': 'Rest (Sleep)', 'checked': false},
    {'icon': Icons.directions_walk, 'label': 'Movement (Zone 1-2)', 'checked': false},
  ];

  showDialog(
    context: context,
    barrierDismissible: false,
    builder: (dialogContext) {
      return StatefulBuilder(
        builder: (dialogContext, setDialogState) {
          return AlertDialog(
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(20),
            ),
            title: const Text(
              'Physiological Check-in',
              style: TextStyle(fontWeight: FontWeight.bold),
            ),
            content: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Text(
                  'Rewire Principle: You cannot regulate emotions if your basic needs are unmet.',
                  style: TextStyle(fontSize: 13, fontStyle: FontStyle.italic),
                ),
                const Divider(height: 30),
                ...needs.map(
                  (need) => CheckboxListTile(
                    secondary: Icon(need['icon'], color: Colors.blueAccent),
                    title: Text(need['label']),
                    value: need['checked'] as bool,
                    onChanged: (val) {
                      setDialogState(() => need['checked'] = val ?? false);
                    },
                  ),
                ),
              ],
            ),
            actions: [
              TextButton(
                onPressed: () {
                  Navigator.pop(dialogContext);
                  onContinueToIntervention();
                },
                child: const Text('Skip'),
              ),
              ElevatedButton(
                onPressed: () {
                  final needsPayload = {
                    'hydration': needs[0]['checked'] as bool,
                    'fuel': needs[1]['checked'] as bool,
                    'rest': needs[2]['checked'] as bool,
                    'movement': needs[3]['checked'] as bool,
                  };
                  onCheckedNeeds(needsPayload);
                  Navigator.pop(dialogContext);
                  onContinueToIntervention();
                },
                child: const Text("I've Checked These"),
              ),
            ],
          );
        },
      );
    },
  );
}

Future<void> showDailyCheckInDialog(BuildContext context) async {
  double sleepHours = 7.0;
  int hydration = 3;
  int foodQuality = 3;
  double movementMinutes = 30.0;
  int stressLevel = 3;

  await showDialog<void>(
    context: context,
    builder: (dialogContext) {
      return StatefulBuilder(
        builder: (dialogContext, setDialogState) {
          Widget ratingButtons(
            int value,
            ValueChanged<int> onChanged, {
            bool isStress = false,
          }) {
            return Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: List.generate(5, (i) {
                final selected = (i + 1) == value;
                final color = isStress ? Colors.red : const Color(0xFF5B9B96);
                return Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 4),
                  child: GestureDetector(
                    onTap: () => onChanged(i + 1),
                    child: Container(
                      width: 36,
                      height: 36,
                      alignment: Alignment.center,
                      decoration: BoxDecoration(
                        color: selected ? color : Colors.grey[200],
                        borderRadius: BorderRadius.circular(8),
                      ),
                      child: Text(
                        '${i + 1}',
                        style: TextStyle(
                          fontWeight: FontWeight.w600,
                          color: selected ? Colors.white : Colors.grey[700],
                        ),
                      ),
                    ),
                  ),
                );
              }),
            );
          }

          return AlertDialog(
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(20),
            ),
            title: const Text(
              'Daily Check-In',
              style: TextStyle(fontWeight: FontWeight.bold),
            ),
            content: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'Sleep (hours)',
                    style: TextStyle(fontWeight: FontWeight.w600),
                  ),
                  Slider(
                    value: sleepHours,
                    min: 0,
                    max: 12,
                    divisions: 24,
                    label: sleepHours.toStringAsFixed(1),
                    onChanged: (v) => setDialogState(() => sleepHours = v),
                  ),
                  const SizedBox(height: 12),
                  const Text(
                    'Hydration',
                    style: TextStyle(fontWeight: FontWeight.w600),
                  ),
                  const SizedBox(height: 8),
                  ratingButtons(
                    hydration,
                    (v) => setDialogState(() => hydration = v),
                  ),
                  const SizedBox(height: 12),
                  const Text(
                    'Food Quality',
                    style: TextStyle(fontWeight: FontWeight.w600),
                  ),
                  const SizedBox(height: 8),
                  ratingButtons(
                    foodQuality,
                    (v) => setDialogState(() => foodQuality = v),
                  ),
                  const SizedBox(height: 12),
                  const Text(
                    'Movement (minutes)',
                    style: TextStyle(fontWeight: FontWeight.w600),
                  ),
                  Slider(
                    value: movementMinutes,
                    min: 0,
                    max: 180,
                    divisions: 18,
                    label: movementMinutes.toInt().toString(),
                    onChanged: (v) => setDialogState(() => movementMinutes = v),
                  ),
                  const SizedBox(height: 12),
                  const Text(
                    'Stress Level',
                    style: TextStyle(fontWeight: FontWeight.w600),
                  ),
                  const SizedBox(height: 8),
                  ratingButtons(
                    stressLevel,
                    (v) => setDialogState(() => stressLevel = v),
                    isStress: true,
                  ),
                ],
              ),
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(dialogContext),
                child: const Text('Skip'),
              ),
              ElevatedButton(
                onPressed: () async {
                  final messenger = ScaffoldMessenger.of(context);
                  Navigator.pop(dialogContext);
                  try {
                    await ApiClient.createDailyCheck({
                      'sleep_hours': sleepHours,
                      'hydration_rating': hydration,
                      'food_quality': foodQuality,
                      'movement_minutes': movementMinutes.toInt(),
                      'stress_level': stressLevel,
                    });
                    if (context.mounted) {
                      messenger.showSnackBar(
                        const SnackBar(content: Text('Check-in saved!')),
                      );
                    }
                  } catch (e) {
                    if (context.mounted) {
                      messenger.showSnackBar(
                        const SnackBar(
                          content: Text('Failed to save check-in. Please try again.'),
                        ),
                      );
                    }
                  }
                },
                style: ElevatedButton.styleFrom(
                  backgroundColor: const Color(0xFF5B9B96),
                  foregroundColor: Colors.white,
                ),
                child: const Text('Save Check-In'),
              ),
            ],
          );
        },
      );
    },
  );
}

void showGoalPickerSheet({
  required BuildContext context,
  required GoalService goalService,
  required VoidCallback onGoalUpdated,
}) {
  showModalBottomSheet(
    context: context,
    shape: const RoundedRectangleBorder(
      borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
    ),
    builder: (sheetContext) {
      return Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Set Recovery Goal',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 8),
            const Text(
              'How many consecutive days do you want to aim for?',
              style: TextStyle(fontSize: 13, color: Colors.grey),
            ),
            const SizedBox(height: 16),
            Wrap(
              spacing: 12,
              children: [3, 7, 14, 30].map((days) {
                return ActionChip(
                  label: Text('$days days'),
                  onPressed: () async {
                    await goalService.setGoalDays(days);
                    await goalService.clearGoalCompleted();
                    if (sheetContext.mounted) Navigator.pop(sheetContext);
                    onGoalUpdated();
                  },
                );
              }).toList(),
            ),
            const SizedBox(height: 16),
          ],
        ),
      );
    },
  );
}
