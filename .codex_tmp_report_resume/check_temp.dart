import 'dart:io';
void main() {
  print('TEMP=${Platform.environment['TEMP']}');
  print('TMP=${Platform.environment['TMP']}');
  print('systemTemp=${Directory.systemTemp.path}');
}
