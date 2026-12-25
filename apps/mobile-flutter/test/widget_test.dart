import 'package:flutter_test/flutter_test.dart';
import 'package:tradefx_mobile/core/theme/tradefx_theme.dart';

void main() {
  test('TradeFX 3-theme tokens match Design DNA status copy', () {
    expect(pixelTokens.statusCopy('RUNNING'), 'HUNTING');
    expect(pixelTokens.statusCopy('OFFLINE'), 'KO');
    expect(darkTerminalTokens.statusCopy('RUNNING'), 'ACTIVE');
    expect(cleanFintechTokens.statusCopy('CIRCUIT_BREAKER_TRIPPED'), 'Protected');
  });
}
