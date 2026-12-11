import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'config.dart';

void main() => runApp(const MovieHashigoApp());

class MovieHashigoApp extends StatelessWidget {
  const MovieHashigoApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'TOHOはしごナビ（関東版）',
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(seedColor: Colors.red.shade800),
        useMaterial3: true,
      ),
      home: const MovieSelectPage(),
    );
  }
}

class ShowtimeSlot {
  final String movieTitle;
  final String screen;
  final int startMinutes;
  final int durationMinutes;

  ShowtimeSlot({
    required this.movieTitle,
    required this.screen,
    required this.startMinutes,
    required this.durationMinutes,
  });

  factory ShowtimeSlot.fromJson(Map<String, dynamic> json) {
    return ShowtimeSlot(
      movieTitle: json['movieTitle'] ?? '',
      screen: json['screen'] ?? '',
      startMinutes: json['startMinutes'] ?? 0,
      durationMinutes: json['durationMinutes'] ?? 120,
    );
  }

  int get endMinutes => startMinutes + durationMinutes;

  String _fmt(int m) =>
      '${((m ~/ 60) % 24).toString().padLeft(2, '0')}:${(m % 60).toString().padLeft(2, '0')}';

  String get startText => _fmt(startMinutes);
  String get endText => _fmt(endMinutes);
}

enum PlanSortType {
  startAsc('始まるのが早い順'),
  endAsc('終わるのが早い順'),
  waitAsc('待ち時間の短い順'),
  startDesc('始まるのが遅い順');

  final String label;
  const PlanSortType(this.label);
}

// ==========================================
// 画面①：劇場切り替え＆作品選択画面
// ==========================================
class MovieSelectPage extends StatefulWidget {
  const MovieSelectPage({super.key});

  @override
  State<MovieSelectPage> createState() => _MovieSelectPageState();
}

class _MovieSelectPageState extends State<MovieSelectPage> {
  TheaterInfo _selectedTheater = kantoTheaters.first;
  List<ShowtimeSlot> _allShowtimes = [];
  String _updatedAt = '読込中...';
  bool _isLoading = true;
  String? _errorMsg;
  final Set<String> _selected = {};

  @override
  void initState() {
    super.initState();
    _fetchSchedule();
  }

  Future<void> _fetchSchedule() async {
    setState(() {
      _isLoading = true;
      _errorMsg = null;
      _selected.clear();
    });
    try {
      final url =
          '$githubBaseDataUrl/${_selectedTheater.id}.json?t=${DateTime.now().millisecondsSinceEpoch}';
      final res = await http.get(Uri.parse(url));
      if (res.statusCode == 200) {
        final data = jsonDecode(utf8.decode(res.bodyBytes));
        final List list = data['showtimes'] ?? [];
        setState(() {
          _updatedAt = data['updated_at'] ?? '';
          _allShowtimes = list.map((e) => ShowtimeSlot.fromJson(e)).toList();
          _isLoading = false;
        });
      } else {
        setState(() {
          _errorMsg = 'データ取得エラー (${res.statusCode})\nGitHub側でデータ更新が実行済みか確認してください';
          _isLoading = false;
        });
      }
    } catch (e) {
      setState(() {
        _errorMsg = '通信エラー: config.dartのURLまたはネット接続を確認してください';
        _isLoading = false;
      });
    }
  }

  List<String> get _titles =>
      _allShowtimes.map((e) => e.movieTitle).toSet().toList();

  void _goToPlanPage() {
    Navigator.push(
      context,
      MaterialPageRoute(
        builder: (context) => PlanResultPage(
          theaterName: _selectedTheater.name,
          allShowtimes: _allShowtimes,
          selectedTitles: _selected.toList(),
          updatedAt: _updatedAt,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final titles = _titles;

    return Scaffold(
      appBar: AppBar(
        title: const Text('TOHOはしごナビ（関東）', style: TextStyle(fontSize: 18)),
        backgroundColor: Theme.of(context).colorScheme.inversePrimary,
        actions: [
          IconButton(icon: const Icon(Icons.refresh), onPressed: _fetchSchedule),
        ],
      ),
      body: Column(
        children: [
          // 劇場切り替えバー
          Container(
            width: double.infinity,
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            color: Colors.red.shade50,
            child: Row(
              children: [
                Icon(Icons.location_on, color: Colors.red.shade800, size: 20),
                const SizedBox(width: 6),
                const Text('劇場: ',
                    style: TextStyle(fontWeight: FontWeight.bold)),
                Expanded(
                  child: DropdownButton<TheaterInfo>(
                    value: _selectedTheater,
                    isExpanded: true,
                    isDense: true,
                    items: kantoTheaters.map((th) {
                      return DropdownMenuItem(
                        value: th,
                        child: Text(
                          '[${th.area}] ${th.name}',
                          style: const TextStyle(
                              fontWeight: FontWeight.bold, fontSize: 14),
                          overflow: TextOverflow.ellipsis,
                        ),
                      );
                    }).toList(),
                    onChanged: (val) {
                      if (val != null && val != _selectedTheater) {
                        setState(() => _selectedTheater = val);
                        _fetchSchedule();
                      }
                    },
                  ),
                ),
              ],
            ),
          ),
          // 選択中作品＆一括解除エリア
          if (!_isLoading && _errorMsg == null)
            Container(
              width: double.infinity,
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 10),
              decoration: BoxDecoration(
                color: Colors.grey.shade100,
                border: Border(bottom: BorderSide(color: Colors.grey.shade300)),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Expanded(
                        child: Text(
                          '観たい映画を2〜5本選択（$_updatedAt）',
                          style: const TextStyle(
                              fontWeight: FontWeight.bold, fontSize: 13),
                        ),
                      ),
                      OutlinedButton.icon(
                        onPressed: _selected.isEmpty
                            ? null
                            : () => setState(() => _selected.clear()),
                        icon: const Icon(Icons.deselect, size: 16),
                        label: const Text(
                          'すべて解除',
                          style: TextStyle(
                              fontWeight: FontWeight.bold, fontSize: 12),
                        ),
                        style: OutlinedButton.styleFrom(
                          foregroundColor: Colors.red.shade800,
                          backgroundColor: _selected.isEmpty
                              ? Colors.grey.shade200
                              : Colors.white,
                          side: BorderSide(
                            color: _selected.isEmpty
                                ? Colors.grey.shade400
                                : Colors.red.shade800,
                            width: 1.5,
                          ),
                          padding: const EdgeInsets.symmetric(
                              horizontal: 10, vertical: 6),
                          minimumSize: Size.zero,
                          tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Container(
                    width: double.infinity,
                    padding: const EdgeInsets.all(8),
                    decoration: BoxDecoration(
                      color: Colors.white,
                      borderRadius: BorderRadius.circular(8),
                      border: Border.all(color: Colors.grey.shade300),
                    ),
                    child: _selected.isEmpty
                        ? const Text(
                            '選択中の作品: なし（下のリストから最大5本まで選択）',
                            style: TextStyle(fontSize: 12, color: Colors.grey),
                          )
                        : Wrap(
                            spacing: 6,
                            runSpacing: 4,
                            children: _selected.map((title) {
                              return InputChip(
                                label: Text(
                                  title,
                                  style: const TextStyle(
                                      fontSize: 12,
                                      fontWeight: FontWeight.bold),
                                ),
                                backgroundColor: Colors.red.shade50,
                                deleteIconColor: Colors.red.shade800,
                                materialTapTargetSize:
                                    MaterialTapTargetSize.shrinkWrap,
                                visualDensity: VisualDensity.compact,
                                onDeleted: () {
                                  setState(() => _selected.remove(title));
                                },
                              );
                            }).toList(),
                          ),
                  ),
                ],
              ),
            ),
          // 作品リストエリア
          Expanded(
            child: _isLoading
                ? const Center(child: CircularProgressIndicator())
                : _errorMsg != null
                    ? Center(
                        child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Text(_errorMsg!, textAlign: TextAlign.center),
                      ))
                    : ListView.separated(
                        itemCount: titles.length,
                        separatorBuilder: (_, _) => const Divider(height: 1),
                        itemBuilder: (context, index) {
                          final title = titles[index];
                          final count = _allShowtimes
                              .where((s) => s.movieTitle == title)
                              .length;
                          final isChecked = _selected.contains(title);

                          return Container(
                            color: isChecked ? Colors.red.shade50 : null,
                            child: CheckboxListTile(
                              value: isChecked,
                              title: Text(
                                title,
                                style: const TextStyle(
                                    fontWeight: FontWeight.bold),
                              ),
                              subtitle: Text('本日の上映回数: $count回'),
                              activeColor: Colors.red.shade800,
                              onChanged: (val) {
                                setState(() {
                                  if (val == true) {
                                    if (_selected.length < 5) {
                                      _selected.add(title);
                                    } else {
                                      ScaffoldMessenger.of(context)
                                          .showSnackBar(
                                        const SnackBar(
                                          content: Text('最大5本まで選択できます'),
                                          duration: Duration(seconds: 1),
                                        ),
                                      );
                                    }
                                  } else {
                                    _selected.remove(title);
                                  }
                                });
                              },
                            ),
                          );
                        },
                      ),
          ),
        ],
      ),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: ElevatedButton.icon(
            onPressed: _selected.length >= 2 ? _goToPlanPage : null,
            style: ElevatedButton.styleFrom(
              backgroundColor: Colors.red.shade800,
              foregroundColor: Colors.white,
              padding: const EdgeInsets.symmetric(vertical: 14),
            ),
            icon: const Icon(Icons.search),
            label: Text(
              _selected.length < 2
                  ? '2本以上選択してください（現在 ${_selected.length}本）'
                  : 'はしごプランを検索する（${_selected.length}本選択中）',
              style: const TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
            ),
          ),
        ),
      ),
    );
  }
}

// ==========================================
// 画面②：プラン結果＆代替条件提案画面
// ==========================================
class PlanResultPage extends StatefulWidget {
  final String theaterName;
  final List<ShowtimeSlot> allShowtimes;
  final List<String> selectedTitles;
  final String updatedAt;

  const PlanResultPage({
    super.key,
    required this.theaterName,
    required this.allShowtimes,
    required this.selectedTitles,
    required this.updatedAt,
  });

  @override
  State<PlanResultPage> createState() => _PlanResultPageState();
}

class _PlanResultPageState extends State<PlanResultPage> {
  int _minBreak = 10;
  int _maxWait = 120;
  PlanSortType _sortType = PlanSortType.waitAsc;
  bool _showAllPlans = false;

  int _totalWaitMinutes(List<ShowtimeSlot> plan) {
    int total = 0;
    for (int i = 1; i < plan.length; i++) {
      total += plan[i].startMinutes - plan[i - 1].endMinutes;
    }
    return total;
  }

  List<List<ShowtimeSlot>> _searchWithCondition(int minBreak, int maxWait) {
    final targets = widget.selectedTitles;
    if (targets.length < 2) return [];

    final grouped = {
      for (final t in targets)
        t: widget.allShowtimes.where((s) => s.movieTitle == t).toList()
    };

    final List<List<ShowtimeSlot>> results = [];

    void search(List<ShowtimeSlot> current, Set<String> used) {
      if (current.length == targets.length) {
        results.add(List.from(current));
        return;
      }
      for (final t in targets) {
        if (used.contains(t)) continue;
        for (final slot in grouped[t]!) {
          final gap = current.isEmpty
              ? 0
              : slot.startMinutes - current.last.endMinutes;
          if (current.isEmpty || (gap >= minBreak && gap <= maxWait)) {
            used.add(t);
            current.add(slot);
            search(current, used);
            current.removeLast();
            used.remove(t);
          }
        }
      }
    }

    search([], {});

    results.sort((a, b) {
      switch (_sortType) {
        case PlanSortType.startAsc:
          return a.first.startMinutes.compareTo(b.first.startMinutes);
        case PlanSortType.endAsc:
          return a.last.endMinutes.compareTo(b.last.endMinutes);
        case PlanSortType.waitAsc:
          return _totalWaitMinutes(a).compareTo(_totalWaitMinutes(b));
        case PlanSortType.startDesc:
          return b.first.startMinutes.compareTo(a.first.startMinutes);
      }
    });

    return results;
  }

  List<Map<String, dynamic>> _findAlternativeSuggestions() {
    final candidates = [
      {'minBreak': 5, 'maxWait': _maxWait, 'label': '最低休憩を「5分以上」に短縮する'},
      {'minBreak': 0, 'maxWait': _maxWait, 'label': '最低休憩を「0分（連続鑑賞）」にする'},
      {'minBreak': _minBreak, 'maxWait': 180, 'label': '最大待ち時間を「3時間以内」に広げる'},
      {'minBreak': _minBreak, 'maxWait': 600, 'label': '最大待ち時間を「制限なし」にする'},
      {'minBreak': 5, 'maxWait': 600, 'label': '休憩「5分以上」＋待ち「制限なし」にする'},
      {'minBreak': 0, 'maxWait': 600, 'label': '休憩「0分以上」＋待ち「制限なし」にする'},
    ];

    final List<Map<String, dynamic>> validOptions = [];
    for (final c in candidates) {
      final b = c['minBreak'] as int;
      final w = c['maxWait'] as int;
      if (b == _minBreak && w == _maxWait) continue;

      final plans = _searchWithCondition(b, w);
      if (plans.isNotEmpty) {
        validOptions.add({
          'minBreak': b,
          'maxWait': w,
          'label': c['label'],
          'count': plans.length,
        });
      }
    }
    return validOptions;
  }

  @override
  Widget build(BuildContext context) {
    final allPlans = _searchWithCondition(_minBreak, _maxWait);
    final visiblePlans = (!_showAllPlans && allPlans.length > 10)
        ? allPlans.take(10).toList()
        : allPlans;

    return Scaffold(
      appBar: AppBar(
        title: Text(allPlans.length > 10 && !_showAllPlans
            ? 'おすすめ上位10件（全${allPlans.length}件）'
            : 'はしごプラン（${allPlans.length}件）'),
        backgroundColor: Theme.of(context).colorScheme.inversePrimary,
      ),
      body: Column(
        children: [
          Container(
            width: double.infinity,
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            decoration: BoxDecoration(
              color: Colors.grey.shade100,
              border: Border(bottom: BorderSide(color: Colors.grey.shade300)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '${widget.theaterName}（${widget.selectedTitles.length}本選択）',
                  style: TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.bold,
                      color: Colors.red.shade900),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
                const SizedBox(height: 4),
                Wrap(
                  spacing: 12,
                  runSpacing: 0,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const Text('最低休憩: ',
                            style: TextStyle(
                                fontWeight: FontWeight.bold, fontSize: 13)),
                        DropdownButton<int>(
                          value: _minBreak,
                          isDense: true,
                          items: [0, 5, 10, 15, 20, 30]
                              .map((m) => DropdownMenuItem(
                                  value: m,
                                  child: Text('$m分以上',
                                      style: const TextStyle(fontSize: 13))))
                              .toList(),
                          onChanged: (v) => setState(() => _minBreak = v!),
                        ),
                      ],
                    ),
                    Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const Text('最大待ち: ',
                            style: TextStyle(
                                fontWeight: FontWeight.bold, fontSize: 13)),
                        DropdownButton<int>(
                          value: _maxWait,
                          isDense: true,
                          items: const [
                            DropdownMenuItem(
                                value: 45,
                                child: Text('45分以内',
                                    style: TextStyle(fontSize: 13))),
                            DropdownMenuItem(
                                value: 60,
                                child: Text('60分以内',
                                    style: TextStyle(fontSize: 13))),
                            DropdownMenuItem(
                                value: 120,
                                child: Text('2時間以内',
                                    style: TextStyle(fontSize: 13))),
                            DropdownMenuItem(
                                value: 180,
                                child: Text('3時間以内',
                                    style: TextStyle(fontSize: 13))),
                            DropdownMenuItem(
                                value: 600,
                                child: Text('制限なし',
                                    style: TextStyle(fontSize: 13))),
                          ],
                          onChanged: (v) => setState(() => _maxWait = v!),
                        ),
                      ],
                    ),
                    Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const Text('並び順: ',
                            style: TextStyle(
                                fontWeight: FontWeight.bold, fontSize: 13)),
                        DropdownButton<PlanSortType>(
                          value: _sortType,
                          isDense: true,
                          items: PlanSortType.values
                              .map((type) => DropdownMenuItem(
                                  value: type,
                                  child: Text(type.label,
                                      style: const TextStyle(fontSize: 13))))
                              .toList(),
                          onChanged: (v) => setState(() => _sortType = v!),
                        ),
                      ],
                    ),
                  ],
                ),
              ],
            ),
          ),
          Expanded(
            child: allPlans.isEmpty
                ? _buildEmptyWithSuggestions()
                : ListView.builder(
                    padding: const EdgeInsets.all(12),
                    itemCount: visiblePlans.length +
                        (allPlans.length > 10 && !_showAllPlans ? 1 : 0),
                    itemBuilder: (context, i) {
                      if (i == visiblePlans.length) {
                        return Padding(
                          padding: const EdgeInsets.symmetric(vertical: 8),
                          child: OutlinedButton(
                            onPressed: () =>
                                setState(() => _showAllPlans = true),
                            child: Text('残りの候補をすべて表示する（全${allPlans.length}件）'),
                          ),
                        );
                      }
                      return _buildPlanCard(visiblePlans[i], i);
                    },
                  ),
          ),
        ],
      ),
    );
  }

  Widget _buildEmptyWithSuggestions() {
    final suggestions = _findAlternativeSuggestions();

    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(20),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(Icons.info_outline, size: 48, color: Colors.orange.shade700),
            const SizedBox(height: 12),
            const Text(
              '現在の条件では、プランの候補が\n見つかりませんでした。',
              style: TextStyle(fontWeight: FontWeight.bold, fontSize: 15),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 16),
            if (suggestions.isNotEmpty) ...[
              const Text(
                '以下の条件に変更するとプランが見つかります。\n切り替えますか？',
                style: TextStyle(fontSize: 13, color: Colors.black87),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 12),
              ...suggestions.map((opt) {
                return Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: SizedBox(
                    width: double.infinity,
                    child: ElevatedButton.icon(
                      onPressed: () {
                        setState(() {
                          _minBreak = opt['minBreak'] as int;
                          _maxWait = opt['maxWait'] as int;
                        });
                      },
                      style: ElevatedButton.styleFrom(
                        backgroundColor: Colors.red.shade50,
                        foregroundColor: Colors.red.shade900,
                        side: BorderSide(color: Colors.red.shade300),
                        padding: const EdgeInsets.symmetric(
                            horizontal: 16, vertical: 12),
                      ),
                      icon: const Icon(Icons.auto_fix_high, size: 18),
                      label: Text(
                        '${opt['label']}（${opt['count']}件ヒット）',
                        style: const TextStyle(fontWeight: FontWeight.bold),
                      ),
                    ),
                  ),
                );
              }),
            ] else ...[
              const Text(
                '時間を調整しても選択中の全作品を1日で回る組み合わせがありません。\n前の画面に戻って作品数を1本減らしてみてください。',
                style: TextStyle(fontSize: 13, color: Colors.grey),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 16),
              OutlinedButton.icon(
                onPressed: () => Navigator.pop(context),
                icon: const Icon(Icons.arrow_back),
                label: const Text('作品選択に戻る'),
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildPlanCard(List<ShowtimeSlot> plan, int index) {
    final span = plan.last.endMinutes - plan.first.startMinutes;
    final totalWait = _totalWaitMinutes(plan);
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      elevation: 2,
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Expanded(
                  child: Text(
                    '候補${index + 1}（${plan.first.startText}〜${plan.last.endText}）',
                    style: TextStyle(
                        fontWeight: FontWeight.bold,
                        color: Colors.red.shade900,
                        fontSize: 15),
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                Text('計${span ~/ 60}時間${span % 60}分 / 待ち$totalWait分',
                    style: const TextStyle(fontSize: 12, color: Colors.grey)),
              ],
            ),
            const Divider(),
            ...List.generate(plan.length, (i) {
              final s = plan[i];
              final gap = i > 0 ? s.startMinutes - plan[i - 1].endMinutes : null;
              return Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (gap != null)
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 4),
                      child: Text('↓ 休憩・移動 $gap分',
                          style: TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.bold,
                              color: Colors.green.shade700)),
                    ),
                  Row(
                    children: [
                      Text('${s.startText}〜${s.endText}',
                          style: const TextStyle(fontWeight: FontWeight.bold)),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text('${s.movieTitle} (${s.screen})',
                            overflow: TextOverflow.ellipsis),
                      ),
                    ],
                  ),
                ],
              );
            }),
          ],
        ),
      ),
    );
  }
}
