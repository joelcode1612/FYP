import 'dart:async';
import 'dart:math';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:file_selector/file_selector.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:fyp/core/di/service_locator.dart';
import 'package:fyp/features/property_management/data/primary_property_photo_service.dart';
import 'package:fyp/features/property_management/presentation/widgets/primary_property_photo_panel.dart';
import 'package:fyp/core/config/mobile_config.dart';
import 'package:fyp/core/theme/sitewise_m3.dart';
import 'package:fyp/core/theme/sitewise_theme.dart';
import 'package:fyp/features/property_management/presentation/widgets/address_preview_panel.dart';
import 'package:fyp/features/property_management/presentation/widgets/add_property_form_kit.dart';
import 'package:fyp/features/property_management/presentation/widgets/inspection_request_ui.dart';
import 'package:fyp/shared/presentation/layouts/mobile_app_shell.dart';
import 'package:fyp/core/routing/mobile_navigation.dart';
import 'package:fyp/shared/presentation/layouts/provider_tab_scope.dart';

/// A full address pasted into the single street field, split into the form's
/// four existing fields. Nothing is invented: the postcode must belong to the
/// detected city in the Malaysian location dataset.
class _SplitAddress {
  const _SplitAddress({
    required this.street,
    required this.state,
    required this.city,
    required this.postcode,
  });

  final String street;
  final String state;
  final String city;
  final String postcode;
}

/// Split a pasted full Malaysian address into street / city / state / postcode.
///
/// Returns null for ordinary street-only typing, so this never fights the
/// owner while they are filling the field character by character. It only
/// engages when the text already contains a five-digit postcode AND a known
/// state (or its common W.P. spelling) — the shape of a copied full address.
_SplitAddress? _splitPastedAddress(String raw) {
  final text = raw.replaceAll(RegExp(r'\s+'), ' ').trim();
  if (text.isEmpty) return null;

  final postcodeMatch = RegExp(r'\b(\d{5})\b').firstMatch(text);
  if (postcodeMatch == null) return null;
  final postcode = postcodeMatch.group(1)!;

  final aliases = <String, String>{
    for (final name in MalaysiaLocations.stateNames) name.toLowerCase(): name,
    'w.p. kuala lumpur': 'Kuala Lumpur',
    'wp kuala lumpur': 'Kuala Lumpur',
    'wilayah persekutuan kuala lumpur': 'Kuala Lumpur',
    'w.p. labuan': 'Labuan',
    'wp labuan': 'Labuan',
    'w.p. putrajaya': 'Putrajaya',
    'wp putrajaya': 'Putrajaya',
  };
  final lowered = text.toLowerCase();
  final keys = aliases.keys.toList()
    ..sort((a, b) => b.length.compareTo(a.length));
  String? state;
  String? stateToken;
  for (final key in keys) {
    if (lowered.contains(key)) {
      state = aliases[key];
      stateToken = key;
      break;
    }
  }
  if (state == null || stateToken == null) return null;

  // Prefer the city named in the text; otherwise derive it from the postcode.
  // A locality such as "Kota Damansara" is deliberately left in the street
  // line — it is not a dropdown city and dropping it would lose detail.
  String? city;
  for (final candidate in MalaysiaLocations.citiesFor(state)) {
    final needle = RegExp.escape(candidate.toLowerCase());
    final wholeName = RegExp('(^|[^a-z0-9])$needle([^a-z0-9]|\$)');
    if (wholeName.hasMatch(lowered) &&
        (city == null || candidate.length > city.length)) {
      city = candidate;
    }
  }
  if (city == null ||
      !MalaysiaLocations.postcodesFor(state, city).contains(postcode)) {
    for (final candidate in MalaysiaLocations.citiesFor(state)) {
      if (MalaysiaLocations.postcodesFor(state, candidate).contains(postcode)) {
        city = candidate;
        break;
      }
    }
  }
  if (city == null ||
      !MalaysiaLocations.postcodesFor(state, city).contains(postcode)) {
    return null;
  }

  var street = text;
  for (final token in <String>[stateToken, city, postcode, 'Malaysia']) {
    street = street.replaceAll(
      RegExp(RegExp.escape(token), caseSensitive: false),
      ' ',
    );
  }
  street = street
      .replaceAll(RegExp(r'\s*,\s*'), ', ')
      .replaceAll(RegExp(r'(,\s*)+'), ', ')
      .replaceAll(RegExp(r'\s+'), ' ')
      .replaceAll(RegExp(r'^[\s,]+|[\s,]+$'), '')
      .trim();
  if (street.isEmpty) return null;

  return _SplitAddress(
    street: street,
    state: state,
    city: city,
    postcode: postcode,
  );
}

/// Holds the live form's exit guard for the Provider shell's system-back
/// handler. Only one Add wizard is interactive at a time; the form clears its
/// own registration on dispose.
class AddPropertyLeaveGuard extends Notifier<Future<bool> Function()?> {
  @override
  Future<bool> Function()? build() => null;

  void register(Future<bool> Function() guard) => state = guard;

  void unregister(Future<bool> Function() guard) {
    if (identical(state, guard)) state = null;
  }
}

final addPropertyLeaveGuardProvider =
    NotifierProvider<AddPropertyLeaveGuard, Future<bool> Function()?>(
      AddPropertyLeaveGuard.new,
    );

/// SiteWise Add Property — the ONE create/edit form for the whole Provider
/// workspace, reused unchanged by Property Owners and Agents.
///
/// `/provider/add-property` is its only live route and both provider roles are
/// sent there; no role gets its own copy. What differs between them is decided
/// server-side from the verified token — an owner's new row records ownership,
/// an agent's records the existing management assignment — never by a second
/// form.
///
/// The registration wizard is memory-only until the Review step: Back and
/// Continue keep every controller and choice in this State, and no database
/// row is created while the form is being filled in. The single "Save
/// property" action on Review is the only write; it persists through the
/// authenticated FastAPI endpoint into PostgreSQL (`fyp.rental_properties`
/// with ``verification_status='draft'``), carries the signed address
/// confirmation so verified coordinates are stored, and the backend queues
/// the existing geospatial enrichment on that write. The saved row then moves
/// through the existing verification workflow (documents -> Agent inspection
/// -> Admin review) and remains Draft · Not published until that completes.
///
/// Leaving an unsaved new form — by back navigation or by the Provider dock —
/// asks for confirmation before the in-memory form is discarded.

/// Pure change decision for the Agent correction save path.
///
/// Property text, a queued replacement photo (gallery OR camera) and a legacy
/// selected photo are all real edits. Photo selection never requires an
/// unrelated text field to change; the queue is the authoritative pending
/// state shown as "ready to upload".
bool agentPropertyHasChanges({
  required Map<String, dynamic> patch,
  required bool hasQueuedPhoto,
  required bool hasSelectedPhoto,
}) => patch.isNotEmpty || hasQueuedPhoto || hasSelectedPhoto;

class SitewiseAddPropertyMobilePage extends ConsumerStatefulWidget {
  /// Resume an existing draft (`fyp.rental_properties.id`) from
  /// My listings. Null starts a blank form.
  final String? initialDraftId;

  const SitewiseAddPropertyMobilePage({super.key, this.initialDraftId});

  @override
  ConsumerState<SitewiseAddPropertyMobilePage> createState() =>
      _SitewiseAddPropertyMobilePageState();
}

class _SitewiseAddPropertyMobilePageState
    extends ConsumerState<SitewiseAddPropertyMobilePage> {
  // The Add Property form is the Provider workspace's Add destination. Its
  // palette now points at the shared SiteWise design system instead of
  // carrying a private copy that drifted from the entrepreneur screens.
  static const Color _brand = SitewiseColors.action;
  static const Color _brandStrong = SitewiseM3.primary;
  static const Color _background = SitewiseM3.paper;
  static const Color _ink = SitewiseM3.ink;
  static const Color _muted = SitewiseM3.muted;
  static const Color _border = SitewiseM3.line;
  static const Color _errorInk = Color(0xFFB42318);
  static const Color _errorBorder = Color(0xFFE7A6A0);
  static const Color _green = SitewiseColors.success;

  // Owner runs five steps; the Agent correction path runs four and has no
  // ownership or inspection step. The titles mirror the approved design and
  // describe the existing content of each step.
  static const List<String> _ownerStepNames = <String>[
    'Property details',
    'Location & extras',
    'Property photo',
    'Ownership & review',
    'Request Agent',
  ];

  static const List<String> _agentStepNames = <String>[
    'Property details',
    'Location & extras',
    'Property photo',
    'Review & save',
  ];

  static const List<String> _ownerStepDescriptions = <String>[
    'Enter the basic details of your commercial unit.',
    'Add the address, rental terms and optional property details.',
    'Add a clear photo that shows the property and its frontage.',
    'Upload ownership proof and review the complete listing package.',
    'Choose an Agent and request an inspection of the property.',
  ];

  static const List<String> _agentStepDescriptions = <String>[
    'Update the listing facts returned by the Owner.',
    'Review the rental terms and the verified address.',
    'Replace the cover photograph when it is not usable.',
    'Review your changes before saving the corrected listing.',
  ];

  // The one Agent/Owner Add Property form offers only two property types.
  static const List<String> _supportedPropertyTypes = <String>[
    'Shoplot',
    'Retail Space',
  ];

  static String _newDraftRequestId() {
    final bytes = List<int>.generate(16, (_) => Random.secure().nextInt(256));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    final hex = bytes
        .map((value) => value.toRadixString(16).padLeft(2, '0'))
        .join();
    return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-'
        '${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
  }

  // Cache the theme. Keyboard opening/closing should not allocate and
  // propagate an entirely new ThemeData through the input-heavy wizard.
  late final ThemeData _formTheme = ThemeData(
    useMaterial3: true,
    scaffoldBackgroundColor: _background,
    colorScheme: ColorScheme.fromSeed(
      seedColor: _brand,
      primary: _brand,
      surface: SitewiseM3.surface,
    ),
    fontFamily: kFontFamily,
  );

  final TextEditingController _nameController = TextEditingController();
  final TextEditingController _rentController = TextEditingController();
  final TextEditingController _areaController = TextEditingController();
  final TextEditingController _addressController = TextEditingController();
  final TextEditingController _stateController = TextEditingController();
  final TextEditingController _districtController = TextEditingController();
  final TextEditingController _postcodeController = TextEditingController();
  final TextEditingController _descriptionController = TextEditingController();
  // SITEWISE_OWNER_OPTIONAL_FIELDS_PRESERVE_V1
  // Stored on the existing listing: not new tables or verification flags.
  final TextEditingController _availabilityController = TextEditingController();
  final TextEditingController _floorLevelController = TextEditingController();
  final TextEditingController _frontageController = TextEditingController();
  final TextEditingController _leaseMonthsController = TextEditingController();
  final TextEditingController _depositController = TextEditingController();

  int _step = 1;
  String _propertyType = 'Shoplot';
  String? _floorDescription;
  String? _unitPosition;
  String? _furnishing;
  String? _parkingChoice;
  String? _leaseChoice;
  String? _tenure;
  String? _titleType;
  String? _legacyAvailability;
  DateTime? _availableFrom;
  String? _draftRequestId;
  Map<String, dynamic>? _createAttempt;
  final Set<String> _pendingReplayFields = {};
  Map<String, dynamic> _draftBaseline = {};
  bool _draftLoadFailed = false;
  bool _loadingDraft = false;
  bool _refreshingDraft = false;
  bool _refreshPromptOpen = false;

  // --- Automatic address preview (server-side provider chain) ---------------
  // Debounced auto-search once the required address fields are valid. The
  // confirmed location rides the single Review-step save as signed evidence
  // that the backend re-verifies before storing coordinates.
  Timer? _previewTimer;
  int _previewSeq = 0;
  AddressPreview? _addressPreview;
  bool _previewPending = false;
  String? _previewError;
  (String, String, String, String)? _lastRequestedKey;
  String? _confirmedToken;
  (String, String, String, String)? _confirmedKey;
  String? _confirmedLabel;
  (String, String, String, String)? _previewAddressKey;
  String? _savedFormattedAddress;
  DateTime? _previewExpiresAt;

  String? _validationMessage;

  /// Field-specific errors, rendered under the relevant control. The shared
  /// [PropertyFormRules] produce the messages so web and mobile agree.
  final Map<String, String> _fieldErrors = <String, String>{};

  // Server state: the persisted PostgreSQL draft and its lifecycle.
  // SITEWISE_PRIMARY_PHOTO_UI_V1
  SelectedPropertyPhoto? _selectedPropertyPhoto;
  bool _photoPicking = false;
  String? _photoMessage;
  final List<SelectedPropertyPhoto> _ownerPhotoQueue = [];
  final List<Map<String, dynamic>> _savedOwnerPhotos = [];

  /// Explicit replacement target. A saved photo is identified by its backend
  /// id; a queued photo only exists locally, so it is identified by index.
  /// Both are cleared after success, failure or cancellation.
  String? _replacingPhotoId;
  int? _replacingQueueIndex;
  bool get _photoOperationBusy =>
      _replacingPhotoId != null || _replacingQueueIndex != null;
  final Map<String, dynamic> _agentChoices = {};
  XFile? _ownershipProofFile;

  /// Real size of the picked document, shown only when it is known.
  int? _ownershipProofBytes;
  String? _ownershipDocumentId;
  String? _ownershipUploadedName;
  String? _ownershipUploadStatus;
  bool _uploadingOwnershipProof = false;
  String? _selectedAgentUserId;
  bool _loadingAgentChoices = false;
  bool _submittingToAgent = false;
  bool _submissionComplete = false;
  String _submissionTitle = 'Request sent to Agent';
  double _photoUploadProgress = 0;
  int _photoUploadCompleted = 0;
  int _photoUploadTotal = 0;
  String? _submissionMessage;
  String? _submissionError;
  bool get _photoEditingEnabled {
    final role = ref.read(authNotifierProvider).user?.role;
    return _live && (role == AppRole.owner || role == AppRole.agent);
  }

  PrimaryPropertyPhotoService get _photoService =>
      PrimaryPropertyPhotoService(ServiceLocator.apiClient);

  Future<bool> _uploadSelectedPropertyPhoto() async {
    final selected = _selectedPropertyPhoto;
    final id = _draftId;
    if (selected == null || !_photoEditingEnabled) return true;
    if (id == null) return false;
    try {
      await _photoService.upload(id, selected);
      if (!mounted) return false;
      setState(() {
        _selectedPropertyPhoto = null;
        _photoMessage = null;
      });
      final propertyId = int.tryParse(id);
      if (propertyId != null) {
        ServiceLocator.notifyPropertyMutation(propertyId);
      }
      return true;
    } catch (_) {
      if (mounted)
        setState(
          () => _photoMessage =
              'Property saved as a draft. The photo could not be confirmed. Check the connection and saved photo before retrying.',
        );
      return false;
    }
  }

  /// Adds one photograph. It never clears the queue: an existing cover or
  /// gallery entry is preserved, which is the difference between Add and
  /// Replace.
  Future<void> _addAnotherPhoto() async {
    if (_photoPicking ||
        _photoOperationBusy ||
        _saving ||
        _saveInFlight ||
        !_editable) {
      return;
    }
    setState(() {
      _photoPicking = true;
      _photoMessage = null;
    });
    try {
      final photo = await choosePrimaryPropertyPhoto(
        context,
        title: _savedOwnerPhotos.isEmpty && _ownerPhotoQueue.isEmpty
            ? 'Add a property photo'
            : 'Add another photo',
      );
      if (mounted && photo != null) {
        setState(() => _ownerPhotoQueue.add(photo));
      }
    } on Object catch (e) {
      if (mounted) {
        setState(
          () => _photoMessage = readableFailure(
            e,
            fallback: 'Could not select a photo. Please try again.',
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _photoPicking = false);
    }
  }

  /// Replaces one persisted photograph through the PUT endpoint. The row id,
  /// primary flag and caption are preserved by the backend; the local list is
  /// updated in place so the gallery count cannot grow.
  Future<void> _replaceSavedPhoto(Map<String, dynamic> photo) async {
    final id = _draftId;
    final photoId = '${photo['id'] ?? ''}';
    if (id == null ||
        photoId.isEmpty ||
        _photoPicking ||
        _photoOperationBusy ||
        _saving ||
        _saveInFlight ||
        !_editable) {
      return;
    }
    setState(() {
      _photoPicking = true;
      _replacingPhotoId = photoId;
      _photoMessage = null;
    });
    try {
      final replacement = await choosePrimaryPropertyPhoto(
        context,
        title: 'Replace photo',
      );
      // Cancel: the persisted row and the local preview stay untouched.
      if (replacement == null) return;
      final row = await _photoService.replacePhoto(id, photoId, replacement);
      if (!mounted) return;
      setState(() {
        final index = _savedOwnerPhotos.indexWhere(
          (candidate) => '${candidate['id']}' == photoId,
        );
        if (index >= 0) _savedOwnerPhotos[index] = row;
        _photoMessage = 'Photo replaced.';
      });
      final propertyId = int.tryParse(id);
      if (propertyId != null) {
        ServiceLocator.notifyPropertyMutation(propertyId);
      }
    } catch (e) {
      if (mounted) {
        setState(
          () => _photoMessage = readableFailure(
            e,
            fallback: 'Could not replace this photo. The original was kept.',
          ),
        );
      }
    } finally {
      if (mounted) {
        setState(() {
          _photoPicking = false;
          _replacingPhotoId = null;
        });
      }
    }
  }

  /// Replaces a queued, not-yet-uploaded photograph locally. No API call is
  /// made; the new bytes will be inserted only when the queue is saved.
  Future<void> _replaceQueuedPhoto(int index) async {
    if (index < 0 ||
        index >= _ownerPhotoQueue.length ||
        _photoPicking ||
        _photoOperationBusy ||
        _saving ||
        _saveInFlight ||
        !_editable) {
      return;
    }
    setState(() {
      _photoPicking = true;
      _replacingQueueIndex = index;
      _photoMessage = null;
    });
    try {
      final replacement = await choosePrimaryPropertyPhoto(
        context,
        title: 'Replace photo',
      );
      if (replacement == null || !mounted) return;
      setState(() => _ownerPhotoQueue[index] = replacement);
    } on Object catch (e) {
      if (mounted) {
        setState(
          () => _photoMessage = readableFailure(
            e,
            fallback: 'Could not replace the selected photo.',
          ),
        );
      }
    } finally {
      if (mounted) {
        setState(() {
          _photoPicking = false;
          _replacingQueueIndex = null;
        });
      }
    }
  }

  Future<void> _uploadOwnerPhotoQueue() async {
    final id = _draftId;
    if (_ownerPhotoQueue.isEmpty) return;
    if (_photoOperationBusy) return;
    if (id == null || id.trim().isEmpty) {
      throw StateError('Save the property before uploading its photo.');
    }
    final pending = List<SelectedPropertyPhoto>.of(_ownerPhotoQueue);
    if (mounted) {
      setState(() {
        _photoUploadCompleted = 0;
        _photoUploadTotal = pending.length;
        _photoUploadProgress = 0;
      });
    }
    for (var i = 0; i < pending.length; i++) {
      final photo = pending[i];
      final row = await _photoService.addPhoto(
        id,
        photo,
        // Adding must not demote the existing cover. The backend still makes
        // the very first photo of an empty gallery primary on its own.
        isPrimary: false,
      );
      if (!mounted) return;
      setState(() {
        // A retried upload returns the existing row; never render it twice.
        if (!_savedOwnerPhotos.any(
          (saved) => '${saved['id']}' == '${row['id']}',
        )) {
          _savedOwnerPhotos.add(row);
        }
        _ownerPhotoQueue.remove(photo);
        _photoUploadCompleted = i + 1;
        _photoUploadProgress = (i + 1) / pending.length;
      });
    }
    final propertyId = int.tryParse(id);
    if (propertyId != null) {
      ServiceLocator.notifyPropertyMutation(propertyId);
    }
  }

  Future<void> _chooseOwnershipProof() async {
    try {
      final file = await openFile(
        acceptedTypeGroups: [
          const XTypeGroup(
            label: 'Ownership evidence',
            extensions: ['pdf', 'jpg', 'jpeg', 'png'],
          ),
        ],
      );
      if (file != null && mounted) {
        int? size;
        try {
          size = await file.length();
        } on Object {
          size = null;
        }
        if (!mounted) return;
        setState(() {
          _ownershipProofFile = file;
          _ownershipProofBytes = size;
        });
      }
    } catch (e) {
      if (mounted)
        setState(
          () => _submissionError = readableFailure(
            e,
            fallback: 'Could not select ownership proof. Please try again.',
          ),
        );
    }
  }

  /// Uploads the chosen proof as a distinct operation from any Admin review.
  /// The server return value and a status re-read are both required before the
  /// evidence is treated as uploaded: a metadata row alone is not proof.
  Future<bool> _uploadOwnershipProofToServer() async {
    if (_uploadingOwnershipProof) return false;
    final draftId = _draftId;
    if (draftId == null) {
      setState(
        () => _submissionError =
            'Save the property draft before uploading proof.',
      );
      return false;
    }
    final file = _ownershipProofFile;
    if (file == null) {
      setState(() => _submissionError = 'Choose an ownership document first.');
      return false;
    }
    setState(() {
      _uploadingOwnershipProof = true;
      _submissionError = null;
      _ownershipUploadStatus = 'Uploading…';
    });
    try {
      final bytes = await file.readAsBytes();
      if (bytes.isEmpty)
        throw StateError('The selected ownership document is empty.');
      final lower = file.name.toLowerCase();
      final contentType = lower.endsWith('.pdf')
          ? 'application/pdf'
          : lower.endsWith('.png')
          ? 'image/png'
          : 'image/jpeg';
      final uploaded = await ServiceLocator.propertyVerification.uploadDocument(
        propertyId: draftId.toString(),
        upload: VerificationDocumentUpload(
          dimension: VerificationDimension.ownership,
          documentType: 'ownership_proof',
          filename: file.name,
          bytes: bytes,
          contentType: contentType,
        ),
      );
      final status = await ServiceLocator.propertyVerification
          .statusForProperty(draftId.toString());
      final active = status.documents.where(
        (doc) =>
            doc.verificationType == VerificationDimension.ownership &&
            doc.isActive &&
            doc.documentId == uploaded.documentId,
      );
      if (active.isEmpty) {
        throw StateError('The upload could not be confirmed on the server.');
      }
      if (!mounted) return false;
      setState(() {
        _ownershipDocumentId = uploaded.documentId;
        _ownershipUploadedName = uploaded.originalFilename;
        _ownershipUploadStatus = 'Uploaded — awaiting Agent review';
      });
      final propertyId = int.tryParse(draftId.toString());
      if (propertyId != null) {
        ServiceLocator.notifyPropertyMutation(propertyId);
      }
      return true;
    } catch (e) {
      if (mounted) {
        setState(
          () => _ownershipUploadStatus =
              'Upload failed — ${readableFailure(e, fallback: 'Try again.')}',
        );
      }
      return false;
    } finally {
      if (mounted) setState(() => _uploadingOwnershipProof = false);
    }
  }

  Future<void> _loadOwnershipEvidenceState(String propertyId) async {
    try {
      final status = await ServiceLocator.propertyVerification
          .statusForProperty(propertyId);
      final documents = status.documents
          .where(
            (doc) =>
                doc.verificationType == VerificationDimension.ownership &&
                doc.isActive,
          )
          .toList();
      if (documents.isEmpty || !mounted) return;
      documents.sort(
        (a, b) => (b.uploadedAt ?? '').compareTo(a.uploadedAt ?? ''),
      );
      setState(() {
        _ownershipDocumentId = documents.first.documentId;
        _ownershipUploadedName = documents.first.originalFilename;
        _ownershipUploadStatus = 'Uploaded — awaiting Agent review';
      });
    } on Object {
      // A read failure must not block editing; the backend re-checks at the
      // Agent request and at submission.
    }
  }

  Future<void> _loadAgentChoices() async {
    if (_loadingAgentChoices || _agentChoices.isNotEmpty) return;
    setState(() => _loadingAgentChoices = true);
    try {
      final response = await ServiceLocator.apiClient.get(
        '/api/v1/provider-flow/agents',
      );
      final rows = response['data'];
      if (rows is! List)
        throw StateError('The Agent directory is unavailable.');
      for (final row in rows.whereType<Map>()) {
        final id = row['user_id']?.toString() ?? '';
        final name = row['name']?.toString() ?? '';
        if (id.isNotEmpty && name.isNotEmpty) _agentChoices[id] = name;
      }
    } catch (e) {
      if (mounted)
        setState(
          () => _submissionError = readableFailure(
            e,
            fallback: 'Could not load available Agents.',
          ),
        );
    } finally {
      if (mounted) setState(() => _loadingAgentChoices = false);
    }
  }

  Future<void> _loadExistingAssignment(String propertyId) async {
    if (ref.read(authNotifierProvider).user?.role != AppRole.owner) return;
    try {
      final response = await ServiceLocator.apiClient.get(
        '/api/v1/provider-flow/properties/$propertyId/assignment',
      );
      final assignment = response['data'];
      if (!mounted || assignment is! Map) return;
      _applyAssignmentSummary(Map<String, dynamic>.from(assignment));
    } catch (_) {
      // The saved property remains available if assignment status is offline.
    }
  }

  void _applyAssignmentSummary(Map<String, dynamic> assignment) {
    final status = assignment['workflow_status']?.toString();
    if (!const {
      'requested',
      'accepted',
      'submitted',
      'needs_correction',
    }.contains(status)) {
      return;
    }
    final agentId = assignment['agent_user_id']?.toString();
    final agentName = assignment['agent_name']?.toString();
    if (agentId != null && agentId.isNotEmpty) {
      _selectedAgentUserId = agentId;
      if (agentName != null && agentName.isNotEmpty) {
        _agentChoices[agentId] = agentName;
      }
    }
    _submissionTitle = switch (status) {
      'accepted' => 'Agent accepted the request',
      'submitted' => 'Verification submitted for Admin review',
      'needs_correction' => 'Agent is completing requested corrections',
      _ => 'Request sent to Agent',
    };
    _submissionMessage = switch (status) {
      'accepted' => 'The Agent accepted and is inspecting this property.',
      'submitted' =>
        'The verification was submitted. Property details and evidence are locked during Admin review.',
      'needs_correction' =>
        'The assigned Agent is updating the property and inspection as requested.',
      _ =>
        'Your property and ownership proof were submitted. The selected Agent has been asked to inspect it.',
    };
    _submissionComplete = true;
    _agentInspectionActive = true;
  }

  Future<bool> _saveOwnerDraft() async {
    if (_propertyName.trim().isEmpty) {
      setState(
        () => _serverError = 'Enter a property title before saving this draft.',
      );
      return false;
    }
    final ok = await _persistProperty();
    if (!ok || !mounted) return false;
    await _uploadOwnerPhotoQueue();
    return mounted;
  }

  Future<void> _saveDraft() async {
    if (_saving || _saveInFlight) return;
    setState(() {
      _saveInFlight = true;
      _serverError = null;
    });
    try {
      if (await _saveOwnerDraft() && mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(const SnackBar(content: Text('Draft saved.')));
      }
    } catch (e) {
      if (mounted)
        setState(
          () => _serverError = readableFailure(
            e,
            fallback: 'The draft could not be saved.',
          ),
        );
    } finally {
      if (mounted) setState(() => _saveInFlight = false);
    }
  }

  Future<void> _continueFromPhotos() async {
    if (_saving || _saveInFlight || _photoPicking) return;
    if (_ownerPhotoQueue.any((photo) => photo.bytes.length > 8 * 1024 * 1024)) {
      setState(
        () => _photoMessage =
            'Photos must be 8 MB or smaller. Replace this image with a smaller photo.',
      );
      return;
    }
    setState(() {
      _saveInFlight = true;
      _serverError = null;
    });
    try {
      if (_savedOwnerPhotos.isEmpty && _ownerPhotoQueue.isEmpty) {
        setState(() => _photoMessage = 'Add one property photo to continue.');
        return;
      }
      if (await _saveOwnerDraft()) {
        if (_ownerPhotoQueue.isNotEmpty) await _uploadOwnerPhotoQueue();
        if (_ownerPhotoQueue.isNotEmpty ||
            (_savedOwnerPhotos.isEmpty && _photoUploadCompleted == 0)) {
          return;
        }
        if (mounted) setState(() => _step = 4);
      }
    } catch (e) {
      if (mounted)
        setState(
          () => _photoMessage = readableFailure(
            e,
            fallback:
                'The photo could not be uploaded. Your selected photo is ready to retry.',
          ),
        );
    } finally {
      if (mounted) setState(() => _saveInFlight = false);
    }
  }

  Future<void> _submitToAgent() async {
    if (_submittingToAgent) return;
    if (_draftId == null) {
      setState(
        () => _submissionError = 'Save the property draft before submitting.',
      );
      return;
    }
    final id = _draftId!;
    try {
      final existingResponse = await ServiceLocator.apiClient.get(
        '/api/v1/provider-flow/properties/$id/assignment',
      );
      final existing = existingResponse['data'];
      if (existing is Map &&
          const {
            'requested',
            'accepted',
            'submitted',
            'needs_correction',
          }.contains(existing['workflow_status'])) {
        // This is a read of an already-persisted assignment, not a mutation.
        // Bumping the shared revision here made every workspace screen
        // refetch simply because the form was opened.
        _applyAssignmentSummary(Map<String, dynamic>.from(existing));
        if (mounted) setState(() {});
        return;
      }
      if (_selectedAgentUserId == null) {
        setState(
          () => _submissionError = 'Choose an available Agent to continue.',
        );
        return;
      }
      // Approved design: the request is only sent after an explicit
      // confirmation. The sheet never replaces the real submission path.
      if (!mounted) return;
      final decision = await InspectionConfirmSheet.show(
        context,
        title: 'Send verification request?',
        message:
            'The selected Agent will receive the listing package and ownership '
            'evidence. The property will not be published.',
        confirmLabel: 'Send request',
      );
      if (decision == null || !decision.confirmed || !mounted) return;
      setState(() {
        _submittingToAgent = true;
        _submissionError = null;
      });
      if (!await _saveOwnerDraft()) return;
      await _uploadOwnerPhotoQueue();
      // Step 4 uploads proof as its own operation. The Agent request never
      // submits ownership to the Administrator.
      final verification = await ServiceLocator.propertyVerification
          .statusForProperty(id);
      final hasOwnershipProof = verification.documents.any(
        (doc) =>
            doc.verificationType == VerificationDimension.ownership &&
            doc.isActive,
      );
      if (!hasOwnershipProof) {
        throw StateError(
          'Upload readable ownership proof before requesting an Agent.',
        );
      }

      await ServiceLocator.apiClient.post(
        '/api/v1/provider-flow/properties/$id/request-agent',
        {'agent_user_id': _selectedAgentUserId},
      );
      final confirmed = await ServiceLocator.apiClient.get(
        '/api/v1/provider-flow/properties/$id/assignment',
      );
      final confirmedAssignment = confirmed['data'];
      if (confirmedAssignment is! Map ||
          confirmedAssignment['workflow_status'] != 'requested') {
        throw StateError('The Agent request was not confirmed by the server.');
      }
      final propertyId = int.tryParse(id);
      if (propertyId != null) {
        ServiceLocator.notifyPropertyMutation(propertyId);
      }
      setState(() {
        _submissionComplete = true;
        _submissionTitle = 'Request sent to Agent';
        _submissionMessage =
            'Your property and ownership proof were submitted. The selected Agent has been asked to inspect it.';
      });
    } catch (e) {
      if (mounted)
        setState(
          () => _submissionError = readableFailure(
            e,
            fallback:
                'Submission could not be completed. Your saved draft and completed uploads have been kept.',
          ),
        );
    } finally {
      if (mounted) setState(() => _submittingToAgent = false);
    }
  }

  String? _draftId;
  String _serverStatus = 'draft';
  bool _agentInspectionActive = false;
  String? _rejectionReason;
  bool _saving = false;
  String? _serverError;

  /// Claimed for the whole final save, including its client validation, so a
  /// repeated tap can never issue a second create request.
  bool _saveInFlight = false;

  /// True only after the backend acknowledged the final save. An unsaved new
  /// form is guarded on every exit; a saved form is not.
  bool _savedInSession = false;

  /// Set only when a server-backed save returned successfully. Presentation
  /// only: it drives the draft banner and the header status, and is cleared as
  /// soon as the form is edited again.
  DateTime? _draftSavedAt;

  late final Future<bool> Function() _leaveGuard = _confirmDiscardIfUnsaved;

  /// Read during initState (reading is safe there); kept so the deferred
  /// unregister in dispose never touches a ref that has already been disposed.
  late final AddPropertyLeaveGuard _leaveGuardNotifier;

  String get _propertyName => _nameController.text.trim();
  String get _monthlyRent => _rentController.text.trim();
  String get _builtUpArea => _areaController.text.trim();
  String get _address => _addressController.text.trim();
  String get _stateName => _stateController.text.trim();
  String get _district => _districtController.text.trim();
  String get _postcode => _postcodeController.text.trim();
  String get _availability => _availabilityController.text.trim();
  String get _floorLevel => _floorLevelController.text.trim();
  String get _frontage => _frontageController.text.trim();
  String get _leaseMonths => _leaseMonthsController.text.trim();
  String get _deposit => _depositController.text.trim();
  String? get _numericFloor => switch (_floorDescription) {
    'Basement' => '-1',
    'Ground floor' => '0',
    'First floor' => '1',
    'Second floor' => '2',
    'Third floor or above' => _floorLevel.isEmpty ? null : _floorLevel,
    _ => null,
  };
  int? get _leaseMonthsForRequest => switch (_leaseChoice) {
    '6 months' => 6,
    '1 year' => 12,
    '2 years' => 24,
    '3 years' => 36,
    'Other duration' => int.tryParse(_leaseMonths),
    _ => null,
  };
  bool? get _parkingValue => switch (_parkingChoice) {
    'Available' => true,
    'Not available' => false,
    _ => null,
  };
  bool? get _leaseNegotiable =>
      _leaseChoice == null ? null : _leaseChoice == 'Negotiable';

  /// The record can only be edited while the backend policy allows it
  /// (draft, rejected or corrections-requested). The backend enforces the
  /// same rule; this only disables the UI honestly.
  bool get _editable =>
      !(ref.read(authNotifierProvider).user?.role == AppRole.owner &&
          _agentInspectionActive) &&
      (_draftId == null ||
          _serverStatus == 'draft' ||
          _serverStatus == 'rejected' ||
          _serverStatus == 'information_requested');

  bool get _isAgentEdit =>
      _draftId != null &&
      ref.read(authNotifierProvider).user?.role == AppRole.agent;
  List<String> get _stepNames =>
      _isAgentEdit ? _agentStepNames : _ownerStepNames;
  List<String> get _stepDescriptions =>
      _isAgentEdit ? _agentStepDescriptions : _ownerStepDescriptions;
  int get _stepCount => _stepNames.length;

  static const Set<String> _agentEditableFields = {
    'name',
    'property_type',
    'description',
    'address',
    'city',
    'state',
    'postcode',
    'size_sqft',
    'floor_level',
    'floor_description',
    'frontage_ft',
    'furnishing',
    'unit_position',
    'has_parking',
    'rental_price',
    'availability',
    'lease_duration_months',
    'lease_duration_negotiable',
    'available_from',
    'rental_deposit_myr',
    'tenure',
    'title_type',
  };

  bool get _live => MobileConfig.usesLiveApi;

  /// An existing saved property (including a draft being edited) is never
  /// treated as unsaved; only a new form that has not reached a confirmed
  /// backend save is guarded when the user leaves.
  bool get _hasUnsavedNewProperty => _draftId == null && !_savedInSession;

  @override
  void initState() {
    super.initState();
    // The persistent Provider shell asks this guard before its system-back
    // handler switches away from the Add tab. Writing provider state inside
    // initState is illegal in Riverpod — initState runs while the widget tree
    // is being built — so capture the notifier now and install the guard in a
    // microtask, after the frame has finished building.
    _leaveGuardNotifier = ref.read(addPropertyLeaveGuardProvider.notifier);
    unawaited(
      Future<void>(() {
        if (mounted) _leaveGuardNotifier.register(_leaveGuard);
      }),
    );
    if (!_live) return;
    final id = widget.initialDraftId;
    if (id != null && id.isNotEmpty) {
      _draftId = id;
      unawaited(_resumeDraft(id));
    } else {
      _draftBaseline = _draftFields();
      unawaited(_recoverCreation());
    }
  }

  @override
  void dispose() {
    _previewTimer?.cancel();
    _nameController.dispose();
    _rentController.dispose();
    _areaController.dispose();
    _addressController.dispose();
    _stateController.dispose();
    _districtController.dispose();
    _postcodeController.dispose();
    _descriptionController.dispose();
    _availabilityController.dispose();
    _floorLevelController.dispose();
    _frontageController.dispose();
    _leaseMonthsController.dispose();
    _depositController.dispose();
    // dispose is also part of the build phase, so clear the guard after the
    // frame. The identity check inside unregister() means a late clear cannot
    // remove a guard that a newly opened Add page has since registered.
    unawaited(
      Future<void>(() {
        _leaveGuardNotifier.unregister(_leaveGuard);
      }),
    );
    super.dispose();
  }

  // ---------------------------------------------------------------------------
  // Server lifecycle
  // ---------------------------------------------------------------------------

  Future<void> _loadDraft(
    Future<OwnerListing?> Function() load, {
    String? storageKey,
    bool refreshing = false,
  }) async {
    if (_saving || _refreshingDraft) return;
    setState(() {
      _saving = true;
      _loadingDraft = !refreshing;
      _refreshingDraft = refreshing;
      if (!refreshing) _draftLoadFailed = false;
      _serverError = null;
    });
    try {
      final listing = await load();
      if (!mounted || listing == null) return;
      _applyListing(listing);
      try {
        final photoResponse = await ServiceLocator.apiClient.get(
          '/api/v1/properties/listings/${listing.id}/photos',
        );
        final photos = photoResponse['data'];
        if (photos is List && mounted) {
          _savedOwnerPhotos
            ..clear()
            ..addAll(
              photos.whereType<Map>().map(
                (row) => Map<String, dynamic>.from(row),
              ),
            );
        }
      } catch (_) {
        if (mounted)
          setState(() => _photoMessage = 'Saved photos could not be loaded.');
      }
      await _loadExistingAssignment(listing.id);
      if (storageKey != null) await _forgetCreation(storageKey);
    } catch (error) {
      if (!mounted) return;
      setState(() {
        if (!refreshing) _draftLoadFailed = true;
        _serverError = _readableError(
          error,
          fallback: 'Could not load the saved draft.',
        );
      });
    } finally {
      if (mounted) {
        setState(() {
          _saving = false;
          _loadingDraft = false;
          _refreshingDraft = false;
        });
      }
    }
  }

  Future<void> _resumeDraft(String id) =>
      _loadDraft(() => ServiceLocator.ownerListings.getListing(id));

  bool get _hasUnsavedDraftChanges {
    final current = _draftFields();
    return current.entries.any(
          (entry) => _draftBaseline[entry.key] != entry.value,
        ) ||
        _selectedPropertyPhoto != null ||
        _ownerPhotoQueue.isNotEmpty ||
        _ownershipProofFile != null;
  }

  Future<void> _refreshExistingDraft() async {
    final id = _draftId;
    if (id == null ||
        id.isEmpty ||
        _saving ||
        _refreshingDraft ||
        _refreshPromptOpen) {
      return;
    }
    if (_hasUnsavedDraftChanges) {
      _refreshPromptOpen = true;
      bool? reload;
      try {
        reload = await showDialog<bool>(
          context: context,
          builder: (dialogContext) => AlertDialog(
            title: const Text('Replace unsaved changes?'),
            content: const Text(
              'Refreshing will replace your current form values with the latest '
              'saved property information.',
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.of(dialogContext).pop(false),
                child: const Text('Keep editing'),
              ),
              FilledButton(
                onPressed: () => Navigator.of(dialogContext).pop(true),
                child: const Text('Refresh property'),
              ),
            ],
          ),
        );
      } finally {
        _refreshPromptOpen = false;
      }
      if (reload != true || !mounted) return;
    }
    await _loadDraft(
      () => ServiceLocator.ownerListings.getListing(id),
      refreshing: true,
    );
  }

  Future<void> _recoverCreation() async {
    final key = ServiceLocator.draftRequests.accountKey;
    if (key == null) return;
    await _loadDraft(() async {
      final requestId = _draftRequestId ??= await ServiceLocator.draftRequests
          .read(key);
      if (requestId == null) return null;
      return ServiceLocator.ownerListings.recoverDraft(requestId);
    }, storageKey: key);
  }

  Future<void> _forgetCreation(String? key) async {
    final requestId = _draftRequestId;
    _draftRequestId = null;
    _createAttempt = null;
    _pendingReplayFields.clear();
    if (key == null || requestId == null) return;
    try {
      await ServiceLocator.draftRequests.forget(key, requestId);
    } on Object {
      // The saved row can still be recovered from the retained key.
    }
  }

  void _applyListing(OwnerListing listing) {
    _draftId = listing.id;
    unawaited(_loadOwnershipEvidenceState(listing.id.toString()));
    _serverStatus = listing.verificationStatus;
    _agentInspectionActive = listing.agentInspectionActive;
    _rejectionReason = listing.rejectionReason;
    String text(TextEditingController c, String? v) {
      c.text = v ?? '';
      return c.text;
    }

    // Never round persisted values before returning them to an editable form:
    // editing an unrelated field must not change rent or area implicitly.
    String originalNumber(double? value) {
      if (value == null) return '';
      return value == value.truncateToDouble()
          ? value.toStringAsFixed(0)
          : value.toString();
    }

    text(_nameController, listing.name);
    text(_rentController, originalNumber(listing.rentalPrice));
    text(_areaController, originalNumber(listing.sizeSqft));
    text(_addressController, listing.address);
    text(_stateController, listing.state);
    text(_districtController, listing.city);
    text(_postcodeController, listing.postcode);
    text(_descriptionController, listing.description);
    final availabilityOptions = propertyAvailabilityOptions;
    _legacyAvailability =
        listing.availability != null &&
            !availabilityOptions.contains(listing.availability)
        ? listing.availability
        : null;
    text(
      _availabilityController,
      availabilityOptions.contains(listing.availability)
          ? listing.availability
          : null,
    );
    text(_floorLevelController, originalNumber(listing.floorLevel));
    text(_frontageController, originalNumber(listing.frontageFt));
    text(_leaseMonthsController, listing.leaseDurationMonths?.toString());
    text(_depositController, originalNumber(listing.rentalDepositMyr));
    _floorDescription =
        listing.floorDescription ??
        switch (listing.floorLevel) {
          -1 => 'Basement',
          0 => 'Ground floor',
          1 => 'First floor',
          2 => 'Second floor',
          final value? when value >= 3 => 'Third floor or above',
          _ => null,
        };
    _unitPosition = listing.unitPosition;
    _furnishing = listing.furnishing;
    _parkingChoice = listing.hasParking == null
        ? null
        : listing.hasParking!
        ? 'Available'
        : 'Not available';
    _leaseChoice = listing.leaseDurationNegotiable == true
        ? 'Negotiable'
        : switch (listing.leaseDurationMonths) {
            6 => '6 months',
            12 => '1 year',
            24 => '2 years',
            36 => '3 years',
            _? => 'Other duration',
            _ => null,
          };
    _tenure = listing.tenure;
    _titleType = listing.titleType;
    _availableFrom = DateTime.tryParse(listing.availableFrom ?? '');
    final normalizedType = normalizeCommercialPropertyType(
      listing.propertyType,
    );
    // Existing drafts are not rewritten automatically. If an older
    // type is no longer offered, require the user to choose one.
    _propertyType =
        normalizedType != null &&
            _supportedPropertyTypes.contains(normalizedType)
        ? normalizedType
        : '';
    _recordSavedAddress(listing);
    _draftBaseline = _draftFields();
    setState(() {});
  }

  void _recordSavedAddress(OwnerListing listing) {
    final valid =
        listing.addressValidationStatus == 'validated' &&
        listing.latitude != null &&
        listing.longitude != null;
    _savedFormattedAddress = valid ? listing.addressFormatted : null;
    _confirmedKey = valid ? _currentAddressKey : null;
    _confirmedLabel = _savedFormattedAddress;
    _confirmedToken = null;
    if (valid) {
      // Server-derived coordinates from the saved row: enough to show the
      // compact preview on Review without inventing new signed evidence.
      _addressPreview ??= AddressPreview(
        matchClass: AddressMatchClass.precise,
        components: const <String, bool>{},
        notes: const <String>[],
        addressHash: '',
        formattedAddress: _savedFormattedAddress ?? _address,
        latitude: listing.latitude,
        longitude: listing.longitude,
      );
      _previewAddressKey = _currentAddressKey;
      _lastRequestedKey = _currentAddressKey;
    }
  }

  void _onStateChanged(String? value) {
    if (value == _stateName) return;
    setState(() {
      _stateController.text = value ?? '';
      _districtController.clear();
      _postcodeController.clear();
      _fieldErrors.remove('state');
      _fieldErrors.remove('city');
      _fieldErrors.remove('postcode');
      _validationMessage = null;
    });
    _onAddressFieldsChanged();
  }

  void _onCityChanged(String? value) {
    if (value == _district) return;
    setState(() {
      _districtController.text = value ?? '';
      _postcodeController.clear();
      _fieldErrors.remove('city');
      _fieldErrors.remove('postcode');
      _validationMessage = null;
    });
    _onAddressFieldsChanged();
  }

  void _onPostcodeChanged(String? value) {
    setState(() {
      _postcodeController.text = value ?? '';
      _fieldErrors.remove('postcode');
      _validationMessage = null;
    });
    _onAddressFieldsChanged();
  }

  Map<String, dynamic> _draftFields() {
    final fields =
        OwnerListing(
            id: _draftId ?? '',
            name: '',
            verificationStatus: _serverStatus,
          ).toDraftJson(
            name: _propertyName.isEmpty ? null : _propertyName,
            propertyType: _propertyType,
            description: _descriptionController.text.trim().isEmpty
                ? null
                : _descriptionController.text.trim(),
            address: _address.isEmpty ? null : _address,
            city: _district.isEmpty ? null : _district,
            state: _stateName.isEmpty ? null : _stateName,
            postcode: _postcode.isEmpty ? null : _postcode,
            rentalPrice: double.tryParse(_monthlyRent),
            sizeSqft: double.tryParse(_builtUpArea),
            availability: _availability.isEmpty ? null : _availability,
            floorLevel: _numericFloor,
            floorDescription: _floorDescription,
            frontageFt: _frontage.isEmpty ? null : double.tryParse(_frontage),
            furnishing: _furnishing,
            tenure: _tenure,
            unitPosition: _unitPosition,
            hasParking: _parkingValue,
            leaseDurationMonths: _leaseMonthsForRequest,
            leaseDurationNegotiable: _leaseNegotiable,
            availableFrom: _availableFrom == null
                ? null
                : '${_availableFrom!.year.toString().padLeft(4, '0')}-'
                      '${_availableFrom!.month.toString().padLeft(2, '0')}-'
                      '${_availableFrom!.day.toString().padLeft(2, '0')}',
            rentalDepositMyr: _deposit.isEmpty
                ? null
                : double.tryParse(_deposit),
            titleType: _titleType,
            // F&B use is the SiteWise listing assumption: landlord permission is
            // no longer a form input. 'Yes' is auto-assigned for new drafts; the
            // backend preserves the stored value of existing records on update.
            landlordFnbPermission: 'Yes',
          )
          ..removeWhere(
            (key, _) =>
                key == 'availability' &&
                _availability.isEmpty &&
                _legacyAvailability != null,
          );
    // Confirmed location evidence rides every save (create AND update); the
    // backend re-verifies the signature and the address hash server-side.
    // The final Save itself is the confirmation — no separate button is needed.
    final token = _effectiveConfirmationToken;
    if (token != null) {
      fields['address_confirmation_token'] = token;
    }
    return fields;
  }

  /// The only save action in the wizard, bound to Review's "Save property".
  ///
  /// Validates every mandatory field and the confirmed location before any
  /// write, claims [_saveInFlight] for the whole operation so repeated taps
  /// cannot create two properties, and advances to Confirmation only after the
  /// backend has acknowledged the save.
  Future<void> _saveProperty() async {
    if (_photoPicking ||
        _saveInFlight ||
        _saving ||
        _draftLoadFailed ||
        !_editable) {
      return;
    }
    if (_isAgentEdit) {
      await _saveAgentDraftChanges();
      return;
    }
    setState(() => _saveInFlight = true);
    try {
      FocusManager.instance.primaryFocus?.unfocus();
      if (!_validateCurrentStep()) {
        if (mounted) setState(() {});
        return;
      }
      if (!_confirmationCurrent) {
        if (!mounted) return;
        setState(() {
          _step = 2;
          _fieldErrors['address'] =
              'Verify the property address before saving.';
          _validationMessage = 'Verify the property address before saving.';
        });
        return;
      }
      final saved = await _persistProperty();
      if (!mounted || !saved) return;
      // Upload only after the existing idempotent draft save supplies its ID.
      if (!await _uploadSelectedPropertyPhoto() || !mounted) return;
      setState(() {
        _savedInSession = true;
        _step = 5;
      });
    } finally {
      if (mounted) setState(() => _saveInFlight = false);
    }
  }

  /// Agents save only the fields they changed. The backend independently
  /// checks assignment status and the writable field allowlist.
  Future<void> _saveAgentDraftChanges() async {
    if (_draftId == null ||
        _photoPicking ||
        _saveInFlight ||
        _saving ||
        _draftLoadFailed ||
        !_editable) {
      return;
    }
    final snapshot = _draftFields();
    final patch = Map<String, dynamic>.of(snapshot)
      ..removeWhere(
        (key, value) =>
            !_agentEditableFields.contains(key) || _draftBaseline[key] == value,
      );
    final addressChanged = patch.keys.any(
      const {'address', 'city', 'state', 'postcode'}.contains,
    );
    final confirmation = _effectiveConfirmationToken;
    if ((addressChanged || confirmation != null) && !_confirmationCurrent) {
      setState(() {
        _step = 2;
        _fieldErrors['address'] = 'Verify the updated address before saving.';
        _validationMessage = 'Verify the updated address before saving.';
      });
      return;
    }
    if (confirmation != null && _confirmationCurrent) {
      patch['address_confirmation_token'] = confirmation;
    }
    // Photo selection always lands in _ownerPhotoQueue (gallery AND camera).
    // A queued replacement is a real change even when no text field differs.
    if (!agentPropertyHasChanges(
      patch: patch,
      hasQueuedPhoto: _ownerPhotoQueue.isNotEmpty,
      hasSelectedPhoto: _selectedPropertyPhoto != null,
    )) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('There are no property changes to save.')),
      );
      return;
    }

    setState(() {
      _saveInFlight = true;
      _saving = true;
      _serverError = null;
    });
    try {
      if (patch.isNotEmpty) {
        final saved = await ServiceLocator.ownerListings.updateDraft(
          _draftId!,
          patch,
        );
        if (!mounted) return;
        _applyListing(saved);
      }
      // Persist the queued gallery/camera photo(s) against the SAME property
      // id. The queue keeps any item whose upload fails, so a retry can reuse
      // the local selection instead of losing it.
      await _uploadOwnerPhotoQueue();
      if (!mounted) return;
      if (!await _uploadSelectedPropertyPhoto() || !mounted) return;
      // The draft repository already notified on updateDraft, and each upload
      // helper notified once after its own confirmation. No third bump here.
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(const SnackBar(content: Text('Property changes saved.')));
    } on Object catch (error) {
      if (!mounted) return;
      setState(() {
        _serverError = _readableError(
          error,
          fallback: 'Could not save the property changes.',
        );
      });
    } finally {
      if (mounted) {
        setState(() {
          _saving = false;
          _saveInFlight = false;
        });
      }
    }
  }

  /// The single backend write. Called only by [_saveProperty] after full
  /// validation. Creates the row once with an idempotency request id, then
  /// updates that same row; the backend applies the signed address evidence
  /// and queues the existing geospatial enrichment on either write.
  Future<bool> _persistProperty() async {
    if (_saving || _draftLoadFailed || !_editable) return false;
    if (!_live) {
      setState(() {
        _serverError =
            'Saving a property requires the live SiteWise service '
            '(a demo build keeps no property records).';
      });
      return false;
    }
    final fields = _draftFields();
    final savedAddressKey = _currentAddressKey;
    final changed = Map<String, dynamic>.of(fields)
      ..removeWhere((key, value) => _draftBaseline[key] == value);
    if (_draftId != null && changed.isEmpty) return true;
    setState(() {
      _saving = true;
      _serverError = null;
      _validationMessage = null;
    });
    try {
      final repository = ServiceLocator.ownerListings;
      final OwnerListing saved;
      if (_draftId == null) {
        final key = ServiceLocator.draftRequests.accountKey;
        final requestId = _draftRequestId ??=
            (key == null
                ? null
                : await ServiceLocator.draftRequests.read(key)) ??
            _newDraftRequestId();
        if (key != null) {
          await ServiceLocator.draftRequests.remember(key, requestId);
        }
        final previous = _createAttempt;
        _createAttempt ??= Map.of(fields);
        // A retried create replays only changed fields, but confirmation
        // evidence must ride EVERY attempt: the first attempt may have failed
        // before the server applied it.
        if (previous != null && _effectiveConfirmationToken != null) {
          _pendingReplayFields.add('address_confirmation_token');
        }
        final replayPatch = previous == null
            ? changed
            : (Map<String, dynamic>.of(fields)..removeWhere(
                (key, value) =>
                    previous[key] == value &&
                    !_pendingReplayFields.contains(key),
              ));
        if (previous != null) _pendingReplayFields.addAll(replayPatch.keys);
        saved = await repository.createDraft({
          ...fields,
          'draft_request_id': requestId,
        }, replayPatch: replayPatch);
        if (mounted) await _forgetCreation(key);
      } else {
        saved = await repository.updateDraft(_draftId!, changed);
      }
      if (!mounted) return false;
      setState(() {
        _draftId = saved.id;
        _draftBaseline = fields;
        _serverStatus = saved.verificationStatus;
        _draftSavedAt = DateTime.now();
        if (savedAddressKey == _currentAddressKey) _recordSavedAddress(saved);
      });
      return true;
    } on Object catch (error) {
      if (!mounted) return false;
      setState(() {
        _serverError = _readableError(
          error,
          fallback: 'Could not save the property.',
        );
      });
      return false;
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  String _readableError(Object error, {required String fallback}) {
    if (error is ServiceFailure || error is ResponseFormatFailure) {
      return (error as AppFailure).userMessage;
    }
    if (error is AppFailure) return error.message;
    return fallback;
  }

  // ---------------------------------------------------------------------------
  // Step validation + navigation (client-side guard only; the backend is
  // authoritative at submission time)
  // ---------------------------------------------------------------------------

  String _display(String value) => value.isEmpty ? 'Not provided' : value;

  bool _validateCurrentStep() {
    _fieldErrors.clear();
    if (!_editable) {
      _validationMessage =
          ref.read(authNotifierProvider).user?.role == AppRole.owner &&
              _agentInspectionActive
          ? 'Editing is locked while the assigned Agent is inspecting this property.'
          : 'This property is awaiting review or has been approved, so its details are locked.';
      return false;
    }
    if (_step == 1) _collectDetailsErrors();
    if (_step == 2) _collectLocationErrors();
    if (_step == 4) {
      // Ownership evidence is mandatory before an Agent can be requested;
      // the Server re-checks the readable file at request time.
      _collectDetailsErrors();
      _collectLocationErrors();
      if (_ownershipDocumentId == null) {
        _fieldErrors['ownership_proof'] =
            'Upload readable ownership proof before requesting an Agent.';
      }
    }
    if (_fieldErrors.isNotEmpty) {
      _validationMessage = 'Please correct the highlighted information.';
      return false;
    }
    _validationMessage = null;
    return true;
  }

  void _collectDetailsErrors() {
    _putField('title', PropertyFormRules.titleError(_propertyName));
    _putField(
      'type',
      _supportedPropertyTypes.contains(_propertyType)
          ? PropertyFormRules.propertyTypeError(_propertyType)
          : 'Choose Shoplot or Retail Space.',
    );
    _putField('area', PropertyFormRules.areaError(_builtUpArea));
    _putField(
      'floor_description',
      PropertyFormRules.optionError(
        _floorDescription,
        propertyFloorOptions,
        'the floor level',
      ),
    );
    _putField(
      'floor_level',
      PropertyFormRules.floorNumberError(_floorDescription, _floorLevel),
    );
    _putField(
      'furnishing',
      PropertyFormRules.optionError(
        _furnishing,
        propertyFurnishingOptions,
        'the furnishing condition',
      ),
    );
  }

  void _collectLocationErrors() {
    _putField('rent', PropertyFormRules.rentError(_monthlyRent));
    _putField('address', PropertyFormRules.addressError(_address));
    _putField('state', PropertyFormRules.stateError(_stateName));
    _putField('city', PropertyFormRules.cityError(_stateName, _district));
    _putField(
      'postcode',
      PropertyFormRules.postcodeError(
        _postcode,
        state: _stateName,
        city: _district,
      ),
    );
    _putField(
      'availability',
      PropertyFormRules.optionError(
        _availability,
        propertyAvailabilityOptions,
        'availability',
      ),
    );
    _putField(
      'available_from',
      PropertyFormRules.availableDateError(
        _availability,
        _availableFrom == null ? null : 'set',
      ),
    );
    _putField(
      'lease_duration',
      PropertyFormRules.leaseDurationError(_leaseChoice, _leaseMonths),
    );
    _collectOptionalDetailsErrors();
  }

  void _collectOptionalDetailsErrors() {
    final frontage = _frontage.isEmpty ? null : double.tryParse(_frontage);
    if (_frontage.isNotEmpty &&
        (frontage == null ||
            !frontage.isFinite ||
            frontage < 0 ||
            frontage > 10000)) {
      _putField('frontage_ft', 'Enter a valid frontage in feet.');
    }
    final deposit = _deposit.isEmpty ? null : double.tryParse(_deposit);
    if (_deposit.isNotEmpty &&
        (deposit == null ||
            !deposit.isFinite ||
            deposit < 0 ||
            deposit > 10000000)) {
      _putField('rental_deposit_myr', 'Enter a non-negative rental deposit.');
    }
    if (_leaseChoice == 'Other duration' &&
        PropertyFormRules.leaseDurationError(_leaseChoice, _leaseMonths) !=
            null) {
      _putField('lease_duration', 'Enter a duration between 1 and 360 months.');
    }
    _putField(
      'unit_position',
      PropertyFormRules.optionError(
        _unitPosition,
        propertyUnitPositions,
        'the unit position',
        required: false,
      ),
    );
    _putField(
      'tenure',
      PropertyFormRules.optionError(
        _tenure,
        propertyTenureOptions,
        'the land tenure',
        required: false,
      ),
    );
    _putField(
      'title_type',
      PropertyFormRules.optionError(
        _titleType,
        propertyTitleTypeOptions,
        'the property title type',
        required: false,
      ),
    );
    _putField(
      'parking',
      PropertyFormRules.optionError(
        _parkingChoice,
        propertyParkingOptions,
        'parking availability',
        required: false,
      ),
    );
  }

  void _putField(String key, String? message) {
    if (message != null) _fieldErrors[key] = message;
  }

  Future<void> _goNext() async {
    if (_step >= _stepCount || _saving || _saveInFlight || _draftLoadFailed)
      return;
    FocusManager.instance.primaryFocus?.unfocus();
    if (_isAgentEdit) {
      setState(() {
        _step += 1;
        _fieldErrors.clear();
        _validationMessage = null;
      });
      return;
    }
    if (_step == 4 && !_isAgentEdit) {
      if (!_validateCurrentStep()) {
        if (mounted) setState(() {});
        return;
      }
      if (!_confirmationCurrent) {
        setState(() {
          _step = 2;
          _fieldErrors['address'] =
              'Verify the property address before continuing.';
          _validationMessage = 'Verify the property address before continuing.';
        });
        return;
      }
      setState(() => _saveInFlight = true);
      try {
        if (await _saveOwnerDraft()) {
          if (!mounted) return;
          setState(() {
            _step = 5;
            _validationMessage = null;
          });
          unawaited(_loadAgentChoices());
        }
      } catch (e) {
        if (mounted)
          setState(
            () => _serverError = readableFailure(
              e,
              fallback: 'The property draft could not be saved.',
            ),
          );
      } finally {
        if (mounted) setState(() => _saveInFlight = false);
      }
      return;
    }
    if (!_validateCurrentStep()) {
      if (mounted) setState(() {});
      return;
    }
    setState(() {
      _step += 1;
      _validationMessage = null;
    });
  }

  void _goBack() {
    if (_step <= 1) return;
    FocusManager.instance.primaryFocus?.unfocus();
    setState(() {
      _step -= 1;
      _validationMessage = null;
    });
  }

  void _editStep(int step) {
    FocusManager.instance.primaryFocus?.unfocus();
    setState(() {
      _step = step;
      _validationMessage = null;
    });
    // Step 3 is the only step whose actions depend on persisted state: whether
    // an interrupted capture exists decides if "Resume" may be shown at all.
  }

  void _onTextChanged(String _) {
    // TextField updates itself through its controller. Rebuilding the whole
    // page on every character causes unnecessary keyboard/input jank, so this
    // only rebuilds when there is something to clear.
    if (_validationMessage == null && _draftSavedAt == null) return;
    setState(() {
      _validationMessage = null;
      _draftSavedAt = null;
    });
  }

  /// Ask before abandoning a brand-new, unsaved registration. A saved
  /// property or an existing draft being edited is never treated as unsaved.
  Future<bool> _confirmDiscardIfUnsaved() async {
    if (_photoPicking || _saveInFlight || _saving) return false;
    if (!_hasUnsavedNewProperty) return true;
    if (_saving || _saveInFlight) return false;
    final discard = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Discard unsaved property?'),
        content: const Text(
          'Your property has not been saved. Leaving this page will discard '
          'the information you have entered.',
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Continue editing'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Discard and leave'),
          ),
        ],
      ),
    );
    if (discard == true && _hasUnsavedNewProperty) _discardForm();
    return discard ?? false;
  }

  /// Clear only the in-memory wizard. Called after the user explicitly
  /// confirms discarding, so returning to Add starts a blank form even when
  /// the persistent Provider tab kept this page alive.
  void _discardForm() {
    _selectedPropertyPhoto = null;
    _photoMessage = null;
    _previewTimer?.cancel();
    for (final controller in <TextEditingController>[
      _nameController,
      _rentController,
      _areaController,
      _addressController,
      _stateController,
      _districtController,
      _postcodeController,
      _descriptionController,
      _availabilityController,
      _floorLevelController,
      _frontageController,
      _leaseMonthsController,
      _depositController,
    ]) {
      controller.clear();
    }
    _draftRequestId = null;
    _createAttempt = null;
    _pendingReplayFields.clear();
    ++_previewSeq;
    _step = 1;
    _propertyType = 'Shoplot';
    _floorDescription = null;
    _unitPosition = null;
    _furnishing = null;
    _parkingChoice = null;
    _leaseChoice = null;
    _tenure = null;
    _titleType = null;
    _legacyAvailability = null;
    _availableFrom = null;
    _previewTimer = null;
    _previewAddressKey = null;
    _lastRequestedKey = null;
    _addressPreview = null;
    _previewPending = false;
    _previewError = null;
    _previewExpiresAt = null;
    _confirmedToken = null;
    _confirmedKey = null;
    _confirmedLabel = null;
    _savedFormattedAddress = null;
    _draftBaseline = _draftFields();
    setState(() {
      _fieldErrors.clear();
      _validationMessage = null;
      _serverError = null;
    });
  }

  /// Back navigation on a pushed Add route (drill-in / cold deep link). The
  /// persistent Provider tab delegates system back to the registered guard.
  Future<void> _handleSystemBack() async {
    if (!await _confirmDiscardIfUnsaved() || !mounted) return;
    final navigator = Navigator.of(context);
    if (navigator.canPop()) navigator.pop();
  }

  /// Leave the form for the signed-in role's property listing.
  ///
  /// Inside the Provider shell the listing tab already exists, so the dock
  /// command simply selects it and the form page is kept alive. A draft resumed
  /// as a drill-in cannot see that scope; it pops with [addPropertyDoneResult]
  /// and the shell re-selects `/provider/listings`. A cold deep link has no
  /// shell underneath it, and only that case rebuilds the stack.
  Future<void> _goToListings() async {
    if (!await _confirmDiscardIfUnsaved() || !mounted) return;
    const listings = '/provider/listings';
    final scope = ProviderTabScope.maybeOf(context);
    if (scope != null && scope.handlesRoute(listings)) {
      scope.go(listings);
      return;
    }
    final navigator = Navigator.of(context);
    if (navigator.canPop()) {
      navigator.pop(addPropertyDoneResult);
    } else {
      navigator.pushNamedAndRemoveUntil(listings, (route) => false);
    }
  }

  /// Dock taps while the form is open are tab commands, not new routes.
  ///
  /// When the form is the persistent Provider page the scope is present and
  /// `IndexedStack` switches tabs with no rebuild or second AuthGuard pass. A
  /// resumed draft has no scope: popping with a tab result returns to the shell
  /// that opened it, and a cold deep link falls back to the original route
  /// replacement so the workspace is never stacked twice.
  Future<void> _onDockNavigate(String route) async {
    if (route == '/provider/add-property' ||
        route == '/provider/edit-property') {
      return;
    }
    if (!await _confirmDiscardIfUnsaved() || !mounted) return;
    final scope = ProviderTabScope.maybeOf(context);
    if (scope != null && scope.handlesRoute(route)) {
      scope.go(route);
      return;
    }
    final navigator = Navigator.of(context);
    if (navigator.canPop()) {
      navigator.pop(providerTabResult(route));
      return;
    }
    navigator.pushReplacementNamed(route);
  }

  /// The dock route to highlight while the form is open.
  ///
  /// The owner dock carries an Add slot; the agent dock does not, so the agent
  /// keeps their listing tab selected rather than falling back to Home.
  String _dockRouteFor(List<MobileDestination> destinations) =>
      destinations.any((d) => d.route == '/provider/add-property')
      ? '/provider/add-property'
      : '/provider/listings';

  @override
  Widget build(BuildContext context) {
    final form = Theme(
      data: _formTheme,
      child: Consumer(
        builder: (context, ref, _) {
          // ONE form serves the whole Provider workspace: an owner and an agent
          // both land here, and the only thing that differs between them is the
          // role-scoped dock and what the backend records against the new row
          // (ownership for an owner, an agent assignment for an agent).
          final role = ref.watch(appNotifierProvider.select((s) => s.role));
          final destinations = providerDestinationsFor(role);
          return MobileAppShell(
            title: 'Add property',
            // Task-focused Add Property chrome (SiteWise V2).
            hideTopBar: true,
            currentRoute: _dockRouteFor(destinations),
            // This form is the Provider dock's Add destination: keep the exact
            // Material 3 chrome and the role's provider tabs while it is open.
            m3: true,
            destinations: destinations,
            hideBottomNavOnKeyboard: true,
            onNavigate: _onDockNavigate,
            // Entered from the Owner / Agent workspace as a top-level Add
            // destination, so the header keeps no back arrow — the dock is the
            // way back to the other tabs.
            showBack: false,
            body: SafeArea(
              // The shell's dock already owns the bottom inset; the pinned
              // action bar must sit directly above it without a gap.
              bottom: false,
              child: Column(
                children: <Widget>[
                  _buildPageHeading(),
                  Expanded(
                    child: RefreshIndicator(
                      onRefresh: _refreshExistingDraft,
                      child: SingleChildScrollView(
                        physics: const AlwaysScrollableScrollPhysics(),
                        // Let the user drag to dismiss the keyboard without
                        // forcing the entire provider wizard through extra
                        // input rebuilds.
                        keyboardDismissBehavior:
                            ScrollViewKeyboardDismissBehavior.onDrag,
                        padding: const EdgeInsets.fromLTRB(14, 2, 14, 22),
                        child: Center(
                          child: ConstrainedBox(
                            constraints: const BoxConstraints(maxWidth: 620),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.stretch,
                              children: <Widget>[
                                _buildStepper(),
                                const SizedBox(height: 14),
                                if (_loadingDraft && !_refreshingDraft)
                                  const Padding(
                                    padding: EdgeInsets.only(top: 30),
                                    child: Center(
                                      child: CircularProgressIndicator(),
                                    ),
                                  )
                                else if (_draftLoadFailed)
                                  OutlinedButton(
                                    onPressed: () {
                                      final id = widget.initialDraftId;
                                      if (id == null) {
                                        unawaited(_recoverCreation());
                                      } else {
                                        unawaited(_resumeDraft(id));
                                      }
                                    },
                                    child: const Text('Retry loading draft'),
                                  )
                                else ...<Widget>[
                                  AddPropertyPageIntro(
                                    title: _stepNames[_currentStepIndex],
                                    subtitle:
                                        _stepDescriptions[_currentStepIndex],
                                  ),
                                  const SizedBox(height: 12),
                                  if (_draftSavedAt != null) ...<Widget>[
                                    _buildDraftSavedBanner(),
                                    const SizedBox(height: 10),
                                  ],
                                  _buildMainCard(),
                                ],
                                if (_serverError != null) ...<Widget>[
                                  const SizedBox(height: 14),
                                  _buildServerBanner(
                                    _serverError!,
                                    success: false,
                                  ),
                                ],
                                if (_rejectionReason != null &&
                                    _serverStatus == 'rejected') ...<Widget>[
                                  const SizedBox(height: 14),
                                  _buildServerBanner(
                                    'Administrator requested corrections: $_rejectionReason',
                                    success: false,
                                  ),
                                ],
                              ],
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
                  if (!_submissionComplete) _buildActionBar(),
                ],
              ),
            ),
          );
        },
      ),
    );

    // The persistent Add tab lives inside the shell's PopScope, whose handler
    // asks the registered guard before changing tabs. A pushed Add route is
    // the top route, so it must own system back itself.
    final scope = ProviderTabScope.maybeOf(context);
    final persistentTab =
        scope != null && scope.handlesRoute('/provider/add-property');
    if (persistentTab) return form;
    return PopScope<Object?>(
      canPop: false,
      onPopInvokedWithResult: (didPop, result) {
        if (!didPop) unawaited(_handleSystemBack());
      },
      child: form,
    );
  }

  int get _currentStepIndex => _step.clamp(1, _stepCount) - 1;

  /// The real draft state, never a placeholder: it only reads `saved` after a
  /// server-backed save returned successfully in this session.
  String get _draftStatusLabel {
    if (_saveInFlight || _saving) return 'Saving…';
    if (_draftSavedAt != null) return 'Draft saved';
    return 'Not saved yet';
  }

  AddPropertyStatusTone get _draftStatusTone {
    if (_saveInFlight || _saving) return AddPropertyStatusTone.busy;
    if (_draftSavedAt != null) return AddPropertyStatusTone.saved;
    return AddPropertyStatusTone.neutral;
  }

  Widget _buildPageHeading() {
    final editing = _draftId != null;
    return Padding(
      padding: const EdgeInsets.only(top: 2),
      child: AddPropertyHeader(
        overline: _isAgentEdit ? 'AGENT EDIT' : 'SiteWise PROVIDER',
        title: editing ? 'Edit property' : 'Add property',
        onBack: _saving
            ? null
            : _step > 1 && _step < _stepCount
            ? _goBack
            : _goToListings,
        trailingLabel: _isAgentEdit ? 'Save changes' : 'Save draft',
        trailingBusy: _saveInFlight || _saving,
        onTrailing: _saving || _saveInFlight || !_editable
            ? null
            : _isAgentEdit
            ? _saveProperty
            : _saveDraft,
      ),
    );
  }

  Widget _buildDraftSavedBanner() {
    final savedAt = _draftSavedAt;
    final id = _draftId;
    return AddPropertyDraftBanner(
      label: 'Draft saved',
      reference: id == null || id.length < 8
          ? null
          : id.substring(0, 8).toUpperCase(),
      timestamp: savedAt == null ? null : _relativeSavedLabel(savedAt),
    );
  }

  String _relativeSavedLabel(DateTime savedAt) {
    final delta = DateTime.now().difference(savedAt);
    if (delta.inMinutes < 1) return 'just now';
    if (delta.inMinutes < 60) return '${delta.inMinutes} min ago';
    return '${delta.inHours} h ago';
  }

  Widget _buildStepper() {
    return AddPropertyStepProgress(
      step: _step.clamp(1, _stepCount),
      total: _stepCount,
      statusLabel: _draftStatusLabel,
      statusTone: _draftStatusTone,
    );
  }

  Widget _buildMainCard() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        AddPropertySurface(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(15, 16, 15, 18),
            child: _submissionComplete
                ? _buildSubmitToAgent()
                : _buildCurrentStepContent(),
          ),
        ),
        if (_validationMessage != null) ...<Widget>[
          const SizedBox(height: 10),
          _buildValidationMessage(_validationMessage!),
        ],
      ],
    );
  }

  /// The persistent bottom action area. Labels follow the approved design; the
  /// callbacks are the existing navigation and save handlers, unchanged.
  Widget _buildActionBar() {
    final step = _step.clamp(1, _stepCount);
    final busy =
        _photoPicking || _saving || _saveInFlight || _submittingToAgent;
    final (
      String label,
      Future<void> Function() action,
      String? busyLabel,
    ) = switch ((_isAgentEdit, step)) {
      (true, 4) => ('Save changes', _saveProperty, 'Saving…'),
      (true, _) => ('Continue', _goNext, null),
      (false, 3) => (
        'Save draft & continue',
        _continueFromPhotos,
        'Uploading photo…',
      ),
      (false, 5) => ('Send verification request', _submitToAgent, 'Sending…'),
      (false, 4) => ('Review request', _goNext, null),
      (false, 2) => ('Continue to photo', _goNext, null),
      _ => ('Continue', _goNext, null),
    };
    return AddPropertyActionBar(
      secondaryLabel: step == 1 ? 'Cancel' : 'Back',
      onSecondary: step == 1 ? () => unawaited(_goToListings()) : _goBack,
      secondaryEnabled: !busy,
      primaryLabel: label,
      busyLabel: busyLabel,
      primaryBusy: busy,
      onPrimary: busy || !_editable ? null : () => unawaited(action()),
    );
  }

  Widget _buildCurrentStepContent() {
    switch (_step) {
      case 1:
        return _buildPropertyDetails();
      case 2:
        return _buildLocation();
      case 3:
        return _buildPropertyPhotos();
      case 4:
        return _buildReview();
      case 5:
        return _buildSubmitToAgent();
      default:
        return const SizedBox.shrink();
    }
  }

  Widget _buildPropertyPhotos() {
    final queued = _ownerPhotoQueue;
    final saved = _savedOwnerPhotos;
    final uploading = _photoUploadTotal > 0;
    final busy =
        !_editable ||
        _photoPicking ||
        _photoOperationBusy ||
        _saving ||
        _saveInFlight;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        const AddPropertySectionHeader(
          title: 'Cover photo',
          meta: '1 required',
          subtitle:
              'This image represents the listing in cards and search results.',
        ),
        const SizedBox(height: 12),
        if (queued.isEmpty && saved.isEmpty)
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 22),
            decoration: BoxDecoration(
              color: const Color(0xFFF8FAFD),
              border: Border.all(color: const Color(0xFFDCE2EC)),
              borderRadius: BorderRadius.circular(14),
            ),
            child: Column(
              children: <Widget>[
                const Icon(
                  Icons.add_photo_alternate_outlined,
                  size: 26,
                  color: Color(0xFF8A94A6),
                ),
                const SizedBox(height: 8),
                Text(
                  'No property photo selected yet.',
                  textAlign: TextAlign.center,
                  style: const TextStyle(color: _muted, fontSize: 11.5),
                ),
              ],
            ),
          )
        else ...<Widget>[
          // Persisted photos keep their real order and cover badge. Queued
          // additions are appended, never promoted over an existing cover.
          if (saved.isNotEmpty) _savedPhotoTile(saved.first),
          for (var index = 1; index < saved.length; index++) ...<Widget>[
            const SizedBox(height: 8),
            _savedPhotoTile(saved[index]),
          ],
          for (var index = 0; index < queued.length; index++) ...<Widget>[
            const SizedBox(height: 8),
            _queuedPhotoTile(queued[index], index),
          ],
        ],
        if (uploading) ...<Widget>[
          const SizedBox(height: 10),
          _photoUploadProgressCard(),
        ],
        if (_photoMessage case final message?) ...<Widget>[
          const SizedBox(height: 10),
          _buildInfoNotice(message, tone: AddPropertyNoticeTone.error),
        ],
        const SizedBox(height: 12),
        SizedBox(
          width: double.infinity,
          child: OutlinedButton.icon(
            onPressed: busy ? null : _addAnotherPhoto,
            style: OutlinedButton.styleFrom(
              minimumSize: const Size(0, 46),
              foregroundColor: _ink,
              side: const BorderSide(color: Color(0xFFDCE2EC)),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(11),
              ),
            ),
            icon: const Icon(Icons.add_photo_alternate_outlined, size: 18),
            label: Text(
              queued.isEmpty && saved.isEmpty
                  ? 'Add photo'
                  : 'Add another photo',
            ),
          ),
        ),
        const SizedBox(height: 12),
        const Text(
          'JPG, PNG or WebP · Maximum 8 MB',
          style: TextStyle(color: _muted, fontSize: 11.5, height: 1.4),
        ),
      ],
    );
  }

  static String _formatBytes(int bytes) {
    if (bytes >= 1024 * 1024) {
      return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
    }
    if (bytes >= 1024) return '${(bytes / 1024).round()} KB';
    return '$bytes B';
  }

  String? _savedPhotoName(Map<String, dynamic> photo) {
    for (final key in const <String>['filename', 'original_filename', 'name']) {
      final value = photo[key];
      if (value is String && value.trim().isNotEmpty) return value.trim();
    }
    return null;
  }

  int? _savedPhotoBytes(Map<String, dynamic> photo) {
    for (final key in const <String>['size_bytes', 'file_size', 'bytes']) {
      final value = photo[key];
      if (value is int) return value;
      if (value is String) {
        final parsed = int.tryParse(value);
        if (parsed != null) return parsed;
      }
    }
    return null;
  }

  /// One photograph presented exactly like the approved cover-photo card:
  /// preview with the cover badge, real filename, real size, real status and
  /// the remove action where it is authorised.
  Widget _coverPhotoCard({
    required Widget preview,
    required String name,
    required String status,
    String? sizeLabel,
    bool showCoverBadge = true,
    List<Widget> actions = const <Widget>[],
    Widget? progress,
  }) {
    final meta = <String>[?sizeLabel, status].join(' · ');
    return Container(
      decoration: BoxDecoration(
        color: Colors.white,
        border: Border.all(color: const Color(0xFFDCE2EC)),
        borderRadius: BorderRadius.circular(14),
      ),
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Stack(
            children: <Widget>[
              AspectRatio(aspectRatio: 16 / 10, child: preview),
              if (showCoverBadge)
                Positioned(
                  left: 8,
                  top: 8,
                  child: Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 8,
                      vertical: 4,
                    ),
                    decoration: BoxDecoration(
                      color: const Color(0xFF1F2937),
                      borderRadius: BorderRadius.circular(6),
                    ),
                    child: const Text(
                      'COVER PHOTO',
                      style: TextStyle(
                        color: Colors.white,
                        fontSize: 8.5,
                        height: 1.2,
                        fontWeight: FontWeight.w800,
                        letterSpacing: 0.7,
                      ),
                    ),
                  ),
                ),
            ],
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(11, 9, 11, 10),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                Row(
                  children: <Widget>[
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Text(
                            name,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              color: _ink,
                              fontSize: 12,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            meta,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(color: _muted, fontSize: 10),
                          ),
                        ],
                      ),
                    ),
                    ...actions,
                  ],
                ),
                if (progress != null) ...<Widget>[
                  const SizedBox(height: 8),
                  progress,
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _photoUploadProgressCard() {
    final percent = (_photoUploadProgress.clamp(0.0, 1.0) * 100).round();
    final name = _ownerPhotoQueue.isEmpty
        ? 'Property photo'
        : _ownerPhotoQueue.first.name;
    return Container(
      padding: const EdgeInsets.fromLTRB(11, 10, 11, 11),
      decoration: BoxDecoration(
        color: Colors.white,
        border: Border.all(color: const Color(0xFFDCE2EC)),
        borderRadius: BorderRadius.circular(14),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            children: <Widget>[
              const Icon(
                Icons.upload_file_outlined,
                size: 16,
                color: _brandStrong,
              ),
              const SizedBox(width: 7),
              Expanded(
                child: Text(
                  name,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    color: _ink,
                    fontSize: 12,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              Text(
                '$_photoUploadCompleted of $_photoUploadTotal',
                style: const TextStyle(color: _muted, fontSize: 10),
              ),
            ],
          ),
          const SizedBox(height: 8),
          ClipRRect(
            borderRadius: BorderRadius.circular(4),
            child: LinearProgressIndicator(
              value: _photoUploadProgress,
              minHeight: 5,
              backgroundColor: const Color(0xFFE7EAF0),
              valueColor: const AlwaysStoppedAnimation<Color>(_brand),
            ),
          ),
          const SizedBox(height: 6),
          Row(
            children: <Widget>[
              const Expanded(
                child: Text(
                  'Keep this screen open',
                  style: TextStyle(color: _muted, fontSize: 10),
                ),
              ),
              Text(
                '$percent%',
                style: const TextStyle(
                  color: _ink,
                  fontSize: 10.5,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _queuedPhotoTile(SelectedPropertyPhoto photo, int index) {
    final uploading = _photoUploadTotal > 0;
    final replacing = _replacingQueueIndex == index;
    final actionsEnabled =
        !uploading && !_saving && !_saveInFlight && !_photoOperationBusy;
    return _coverPhotoCard(
      preview: Image.memory(photo.bytes, fit: BoxFit.cover),
      name: photo.name,
      sizeLabel: _formatBytes(photo.bytes.length),
      status: replacing
          ? 'replacing'
          : uploading
          ? 'uploading'
          : 'ready to upload',
      // A queued photo is the cover only when it is the first-ever photo.
      showCoverBadge: _savedOwnerPhotos.isEmpty && index == 0,
      actions: <Widget>[
        if (actionsEnabled)
          TextButton(
            onPressed: () => _replaceQueuedPhoto(index),
            style: TextButton.styleFrom(
              minimumSize: const Size(0, 32),
              padding: const EdgeInsets.symmetric(horizontal: 6),
              foregroundColor: _brandStrong,
            ),
            child: const Text(
              'Replace',
              style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700),
            ),
          ),
        if (actionsEnabled)
          TextButton(
            onPressed: () => setState(() => _ownerPhotoQueue.removeAt(index)),
            style: TextButton.styleFrom(
              minimumSize: const Size(0, 32),
              padding: const EdgeInsets.symmetric(horizontal: 6),
              foregroundColor: const Color(0xFFB42318),
            ),
            child: const Text(
              'Remove',
              style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700),
            ),
          ),
      ],
    );
  }

  Widget _savedPhotoTile(Map<String, dynamic> photo) {
    final isCover = photo['is_primary'] == true;
    final name =
        _savedPhotoName(photo) ?? (isCover ? 'Cover photo' : 'Property photo');
    final bytes = _savedPhotoBytes(photo);
    final photoId = '${photo['id'] ?? ''}';
    final replacing = _replacingPhotoId == photoId;
    final actionsEnabled =
        _editable && !_saving && !_saveInFlight && !_photoOperationBusy;
    return _coverPhotoCard(
      preview: Image.network(
        '${photo['url'] ?? ''}',
        fit: BoxFit.cover,
        errorBuilder: (_, _, _) => const ColoredBox(
          color: Color(0xFFF2F4F7),
          child: Center(child: Icon(Icons.broken_image_outlined)),
        ),
      ),
      name: name,
      sizeLabel: bytes == null ? null : _formatBytes(bytes),
      status: replacing ? 'replacing' : 'uploaded',
      showCoverBadge: isCover,
      actions: <Widget>[
        if (actionsEnabled)
          TextButton(
            onPressed: () => _replaceSavedPhoto(photo),
            style: TextButton.styleFrom(
              minimumSize: const Size(0, 32),
              padding: const EdgeInsets.symmetric(horizontal: 6),
              foregroundColor: _brandStrong,
            ),
            child: const Text(
              'Replace',
              style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700),
            ),
          ),
        if (!isCover)
          TextButton(
            onPressed: !_editable || _saving || _saveInFlight
                ? null
                : () => _setCoverPhoto(photo),
            style: TextButton.styleFrom(
              minimumSize: const Size(0, 32),
              padding: const EdgeInsets.symmetric(horizontal: 6),
              foregroundColor: _brandStrong,
            ),
            child: const Text(
              'Set cover',
              style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700),
            ),
          ),
        if (!_isAgentEdit)
          TextButton(
            onPressed: !_editable || _saving || _saveInFlight
                ? null
                : () => _removeSavedPhoto(photo),
            style: TextButton.styleFrom(
              minimumSize: const Size(0, 32),
              padding: const EdgeInsets.symmetric(horizontal: 6),
              foregroundColor: const Color(0xFFB42318),
            ),
            child: const Text(
              'Remove',
              style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700),
            ),
          ),
      ],
    );
  }

  Future<void> _setCoverPhoto(Map<String, dynamic> photo) async {
    final id = _draftId;
    if (id == null || _photoPicking || _photoOperationBusy) return;
    final photoId = '${photo['id'] ?? ''}';
    if (photoId.isEmpty) return;
    setState(() {
      _photoPicking = true;
      _photoMessage = null;
    });
    try {
      await _photoService.setPrimaryPhoto(id, photoId);
      // Re-read so the single-primary invariant is whatever the backend
      // committed, not a local guess.
      final rows = await _photoService.listPhotos(id);
      if (!mounted) return;
      setState(() {
        _savedOwnerPhotos
          ..clear()
          ..addAll(rows);
        _photoMessage = 'Cover photo updated.';
      });
      final propertyId = int.tryParse(id);
      if (propertyId != null) {
        ServiceLocator.notifyPropertyMutation(propertyId);
      }
    } catch (e) {
      if (mounted) {
        setState(
          () => _photoMessage = readableFailure(
            e,
            fallback: 'Could not select the cover photo.',
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _photoPicking = false);
    }
  }

  Future<void> _removeSavedPhoto(Map<String, dynamic> photo) async {
    final id = _draftId;
    if (id == null || _photoPicking || _photoOperationBusy) return;
    final photoId = '${photo['id'] ?? ''}';
    if (photoId.isEmpty) return;
    setState(() {
      _photoPicking = true;
      _photoMessage = null;
    });
    try {
      await _photoService.removePhoto(id, photoId);
      // The backend promotes the oldest remaining photo when a primary is
      // removed. Re-read instead of reproducing that rule locally.
      final rows = await _photoService.listPhotos(id);
      if (!mounted) return;
      setState(() {
        _savedOwnerPhotos
          ..clear()
          ..addAll(rows);
        _photoMessage = 'Photo removed.';
      });
      final propertyId = int.tryParse(id);
      if (propertyId != null) {
        ServiceLocator.notifyPropertyMutation(propertyId);
      }
    } catch (e) {
      if (mounted) {
        setState(
          () => _photoMessage = readableFailure(
            e,
            fallback: 'Could not remove this photo.',
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _photoPicking = false);
    }
  }

  // Read-only readiness checks. They evaluate the same shared rules the
  // validators use, without writing into [_fieldErrors].
  bool get _detailsComplete =>
      PropertyFormRules.titleError(_propertyName) == null &&
      PropertyFormRules.propertyTypeError(_propertyType) == null &&
      PropertyFormRules.areaError(_builtUpArea) == null &&
      PropertyFormRules.optionError(
            _floorDescription,
            propertyFloorOptions,
            'the floor level',
          ) ==
          null &&
      PropertyFormRules.floorNumberError(_floorDescription, _floorLevel) ==
          null &&
      PropertyFormRules.optionError(
            _furnishing,
            propertyFurnishingOptions,
            'the furnishing condition',
          ) ==
          null;

  bool get _rentalComplete =>
      PropertyFormRules.rentError(_monthlyRent) == null &&
      PropertyFormRules.addressError(_address) == null &&
      PropertyFormRules.stateError(_stateName) == null &&
      PropertyFormRules.cityError(_stateName, _district) == null &&
      PropertyFormRules.postcodeError(
            _postcode,
            state: _stateName,
            city: _district,
          ) ==
          null &&
      PropertyFormRules.optionError(
            _availability,
            propertyAvailabilityOptions,
            'availability',
          ) ==
          null &&
      PropertyFormRules.availableDateError(
            _availability,
            _availableFrom == null ? null : 'set',
          ) ==
          null &&
      PropertyFormRules.leaseDurationError(_leaseChoice, _leaseMonths) == null;

  bool get _addressLocated =>
      _confirmationCurrent ||
      (_addressPreview?.confirmable == true && _previewFresh);

  bool get _photoReady =>
      _savedOwnerPhotos.isNotEmpty || _ownerPhotoQueue.isNotEmpty;

  bool get _ownershipReady => _ownershipDocumentId != null;

  List<AddPropertyChecklistItem>
  get _readinessItems => <AddPropertyChecklistItem>[
    AddPropertyChecklistItem(
      'Property and rental details complete',
      _detailsComplete && _rentalComplete,
    ),
    AddPropertyChecklistItem('Address located or verified', _addressLocated),
    AddPropertyChecklistItem('Property photo uploaded', _photoReady),
    AddPropertyChecklistItem('Ownership evidence uploaded', _ownershipReady),
    AddPropertyChecklistItem('Agent selected', _selectedAgentUserId != null),
  ];

  Widget _buildSubmitToAgent() {
    if (_submissionComplete) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const Icon(
            Icons.check_circle_outline,
            color: SitewiseColors.success,
            size: 44,
          ),
          const SizedBox(height: 10),
          Text(
            _submissionTitle,
            style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
          ),
          const SizedBox(height: 8),
          Text(
            _submissionMessage ??
                'The Agent will review the property and respond to the verification request.',
            style: const TextStyle(color: _muted, fontSize: 12.5, height: 1.5),
          ),
          const SizedBox(height: 16),
          FilledButton(
            onPressed: _goToListings,
            style: FilledButton.styleFrom(
              backgroundColor: _brand,
              foregroundColor: Colors.white,
              minimumSize: const Size(0, 48),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(12),
              ),
            ),
            child: const Text('Back to My Properties'),
          ),
        ],
      );
    }
    final agents = _agentChoices.entries.toList();
    final cover =
        _savedOwnerPhotos
            .where((row) => row['is_primary'] == true)
            .firstOrNull ??
        _savedOwnerPhotos.firstOrNull;
    final queued = _ownerPhotoQueue.firstOrNull;
    final summaryMeta = <String>[
      if (_monthlyRent.isNotEmpty) 'RM $_monthlyRent/month',
      if (_builtUpArea.isNotEmpty) '$_builtUpArea sq ft',
      if (_district.isNotEmpty) _district,
    ].join(' · ');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        const AddPropertySectionHeader(
          title: 'Verification request',
          meta: '1 required',
          subtitle:
              'Confirm the Agent who will inspect this commercial property.',
        ),
        const SizedBox(height: 12),
        AddPropertyChecklist(
          readyTitle: 'Ready to request an inspection',
          pendingTitle: 'Complete these items before requesting an Agent',
          items: _readinessItems,
        ),
        const SizedBox(height: 16),
        const AddPropertyFieldLabel(label: 'Assigned Agent', required: true),
        const SizedBox(height: 6),
        if (_loadingAgentChoices) ...<Widget>[
          const LinearProgressIndicator(minHeight: 3),
          const SizedBox(height: 6),
        ],
        DropdownButtonFormField<String>(
          value: _selectedAgentUserId,
          isExpanded: true,
          decoration: addPropertyFieldDecoration(hint: 'Select an Agent'),
          style: const TextStyle(
            color: _ink,
            fontSize: 13.5,
            fontWeight: FontWeight.w600,
          ),
          icon: const Icon(Icons.expand_more_rounded, size: 18, color: _muted),
          items: [
            for (final entry in agents)
              DropdownMenuItem(
                value: entry.key,
                child: Text(
                  '${entry.value}',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
          ],
          onChanged: _submittingToAgent
              ? null
              : (value) => setState(() => _selectedAgentUserId = value),
        ),
        const SizedBox(height: 5),
        const Text(
          'The Agent receives the listing package and ownership evidence.',
          style: TextStyle(
            color: Color(0xFF6B7A90),
            fontSize: 10.5,
            height: 1.45,
          ),
        ),
        const SizedBox(height: 14),
        Container(
          padding: const EdgeInsets.all(10),
          decoration: BoxDecoration(
            color: Colors.white,
            border: Border.all(color: const Color(0xFFDCE2EC)),
            borderRadius: BorderRadius.circular(12),
          ),
          child: Row(
            children: <Widget>[
              ClipRRect(
                borderRadius: BorderRadius.circular(7),
                child: SizedBox(
                  width: 58,
                  height: 46,
                  child: cover != null
                      ? Image.network(
                          '${cover['url'] ?? ''}',
                          fit: BoxFit.cover,
                          errorBuilder: (_, _, _) => const ColoredBox(
                            color: Color(0xFFF2F4F7),
                            child: Icon(Icons.broken_image_outlined, size: 16),
                          ),
                        )
                      : queued != null
                      ? Image.memory(queued.bytes, fit: BoxFit.cover)
                      : const ColoredBox(
                          color: Color(0xFFF2F4F7),
                          child: Icon(
                            Icons.image_outlined,
                            size: 16,
                            color: Color(0xFF8A94A6),
                          ),
                        ),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      _display(_propertyName),
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        color: _ink,
                        fontSize: 12.5,
                        height: 1.35,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    if (summaryMeta.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 3),
                      Text(
                        summaryMeta,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(color: _muted, fontSize: 10.5),
                      ),
                    ],
                  ],
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        _buildInfoNotice(
          'This requests an inspection; it does not publish the listing. The '
          'Agent reviews the evidence, captures the official 360° tour and '
          'submits the listing to the Administrator.',
        ),
        if (_submissionError case final error?) ...<Widget>[
          const SizedBox(height: 10),
          _buildInfoNotice(error, tone: AddPropertyNoticeTone.error),
        ],
        if (_submittingToAgent) ...<Widget>[
          const SizedBox(height: 12),
          const LinearProgressIndicator(minHeight: 3),
          const SizedBox(height: 6),
          const Text(
            'Saving property, photographs, ownership proof and Agent request…',
            style: TextStyle(color: _muted, fontSize: 10.5),
          ),
        ],
      ],
    );
  }

  /// Required/optional counts shown in the section header. They mirror
  /// [_collectDetailsErrors]: title, type, built-up area, floor level and
  /// furnishing are required, plus the floor number when the unit is on the
  /// third floor or above. Unit position, frontage, parking and description
  /// are optional.
  int get _detailsRequiredCount =>
      _floorDescription == 'Third floor or above' ? 6 : 5;
  static const int _detailsOptionalCount = 4;

  /// Mirrors [_collectLocationErrors]: monthly rent, minimum period and
  /// availability are required, plus the date when availability is dated.
  /// Deposit, land tenure and title type are optional.
  int get _rentalRequiredCount =>
      _availability == 'Available from a specific date' ? 4 : 3;
  static const int _rentalOptionalCount = 3;

  String _requirementMeta(int required, int optional) =>
      '$required required · $optional optional';

  Widget _buildPropertyDetails() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        AddPropertySectionHeader(
          title: 'Property basics',
          meta: _requirementMeta(_detailsRequiredCount, _detailsOptionalCount),
          subtitle: 'Start with the facts an Agent needs to identify the unit.',
        ),
        const SizedBox(height: 14),
        _buildPropertyTypeChoice(),
        const SizedBox(height: 16),
        _buildTextField(
          label: 'Property title',
          controller: _nameController,
          requiredField: true,
          hint: 'e.g. Ground Floor Corner Shoplot at SS15',
          helper: 'Use the location and one useful feature.',
          error: _fieldErrors['title'],
        ),
        const SizedBox(height: 15),
        _buildTextField(
          label: 'Built-up area (sq ft)',
          controller: _areaController,
          requiredField: true,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          hint: 'e.g. 1800',
          error: _fieldErrors['area'],
          onChanged: (_) => setState(() {}),
        ),
        const SizedBox(height: 15),
        _buildSelectField(
          label: 'Floor level',
          value: _floorDescription ?? '',
          hint: 'Select floor level',
          options: propertyFloorOptions,
          requiredField: true,
          searchable: false,
          error: _fieldErrors['floor_description'],
          onSelected: (value) => setState(() {
            _floorDescription = value;
            if (value != 'Third floor or above') _floorLevelController.clear();
            _fieldErrors.remove('floor_description');
            _fieldErrors.remove('floor_level');
          }),
        ),
        if (_floorDescription == 'Third floor or above') ...<Widget>[
          const SizedBox(height: 15),
          _buildTextField(
            label: 'Floor number',
            controller: _floorLevelController,
            requiredField: true,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            hint: 'For example, 4',
            error: _fieldErrors['floor_level'],
          ),
        ],
        const SizedBox(height: 15),
        _buildSelectField(
          label: 'Unit position',
          value: _unitPosition ?? '',
          hint: 'Select unit position',
          options: propertyUnitPositions,
          searchable: false,
          helper: 'Helps Agents understand frontage and access.',
          error: _fieldErrors['unit_position'],
          onSelected: (value) => setState(() => _unitPosition = value),
        ),
        const SizedBox(height: 15),
        _buildTextField(
          label: 'Shop frontage (ft)',
          controller: _frontageController,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          hint: 'e.g. 26',
          helper: 'Approximate width of the shop front.',
          error: _fieldErrors['frontage_ft'],
        ),
        const SizedBox(height: 15),
        _buildSelectField(
          label: 'Furnishing condition',
          value: _furnishing ?? '',
          hint: 'Select a condition',
          options: propertyFurnishingOptions,
          requiredField: true,
          searchable: false,
          error: _fieldErrors['furnishing'],
          onSelected: (value) => setState(() {
            _furnishing = value;
            _fieldErrors.remove('furnishing');
          }),
        ),
        const SizedBox(height: 15),
        _buildParkingChoice(),
        const SizedBox(height: 15),
        _buildTextField(
          label: 'Description',
          controller: _descriptionController,
          hint:
              'Describe the property condition, layout, facilities and other relevant information.',
          helper: 'Optional, but useful for the Agent inspection.',
          maxLines: 4,
        ),
        const SizedBox(height: 14),
        _buildInfoNotice(
          'Nothing is sent until you save a draft or continue. You can save a '
          'partial draft from the header once the title is added.',
        ),
      ],
    );
  }

  Widget _buildPropertyTypeChoice() {
    final choices = _supportedPropertyTypes;
    final error = _fieldErrors['type'];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        const AddPropertyFieldLabel(
          label: 'Commercial property type',
          required: true,
        ),
        const SizedBox(height: 6),
        IntrinsicHeight(
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              for (var index = 0; index < choices.length; index++) ...<Widget>[
                if (index > 0) const SizedBox(width: 9),
                Expanded(
                  child: AddPropertyChoiceTile(
                    label: choices[index],
                    selected: choices[index] == _propertyType,
                    enabled: _editable,
                    onTap: () {
                      FocusManager.instance.primaryFocus?.unfocus();
                      setState(() {
                        _propertyType = choices[index];
                        _fieldErrors.remove('type');
                        _validationMessage = null;
                      });
                    },
                  ),
                ),
              ],
            ],
          ),
        ),
        if (error != null) ...<Widget>[
          const SizedBox(height: 5),
          _buildFieldError(error),
        ],
      ],
    );
  }

  Widget _buildParkingChoice() {
    final error = _fieldErrors['parking'];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        const AddPropertyFieldLabel(label: 'Parking availability'),
        const SizedBox(height: 6),
        IntrinsicHeight(
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              for (
                var index = 0;
                index < propertyParkingOptions.length;
                index++
              ) ...<Widget>[
                if (index > 0) const SizedBox(width: 8),
                Expanded(
                  child: AddPropertyChoiceTile(
                    label: propertyParkingOptions[index],
                    selected: propertyParkingOptions[index] == _parkingChoice,
                    enabled: _editable,
                    onTap: () => setState(() {
                      _parkingChoice = propertyParkingOptions[index];
                      _fieldErrors.remove('parking');
                    }),
                  ),
                ),
              ],
            ],
          ),
        ),
        if (error != null) ...<Widget>[
          const SizedBox(height: 5),
          _buildFieldError(error),
        ],
      ],
    );
  }

  /// Places two related controls side by side only when the logical width can
  /// hold both without clipping; otherwise they stack.
  Widget _fieldPair(Widget first, Widget second) {
    return LayoutBuilder(
      builder: (context, constraints) {
        if (constraints.maxWidth < 330) {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[first, const SizedBox(height: 15), second],
          );
        }
        return Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Expanded(child: first),
            const SizedBox(width: 10),
            Expanded(child: second),
          ],
        );
      },
    );
  }

  Widget _buildLocation() {
    final cityOptions = MalaysiaLocations.citiesFor(_stateName);
    final postcodeOptions = MalaysiaLocations.postcodesFor(
      _stateName,
      _district,
    );

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        AddPropertySectionHeader(
          title: 'Rental terms',
          meta: _requirementMeta(_rentalRequiredCount, _rentalOptionalCount),
          subtitle: 'Set the commercial terms shown to Entrepreneurs.',
        ),
        const SizedBox(height: 14),
        _buildTextField(
          label: 'Monthly rental (RM)',
          controller: _rentController,
          requiredField: true,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          hint: 'e.g. 4800',
          error: _fieldErrors['rent'],
          onChanged: (_) => setState(() {}),
        ),
        const SizedBox(height: 8),
        _rentalRateSummary(),
        const SizedBox(height: 15),
        _buildSelectField(
          label: 'Minimum rental period',
          value: _leaseChoice ?? '',
          hint: 'Select a minimum period',
          options: propertyLeaseOptions,
          requiredField: true,
          searchable: false,
          error: _fieldErrors['lease_duration'],
          onSelected: (value) => setState(() {
            _leaseChoice = value;
            if (value != 'Other duration') _leaseMonthsController.clear();
            _fieldErrors.remove('lease_duration');
          }),
        ),
        if (_leaseChoice == 'Other duration') ...<Widget>[
          const SizedBox(height: 15),
          _buildTextField(
            label: 'Rental period (months)',
            controller: _leaseMonthsController,
            requiredField: true,
            keyboardType: TextInputType.number,
            hint: '1 to 360 months',
            error: _fieldErrors['lease_duration'],
          ),
        ],
        const SizedBox(height: 15),
        _buildSelectField(
          label: 'Availability',
          value: _availability,
          hint: 'Select availability',
          options: propertyAvailabilityOptions,
          requiredField: true,
          searchable: false,
          helper: _legacyAvailability == null
              ? null
              : 'Existing value: $_legacyAvailability. Select an option to update it.',
          error: _fieldErrors['availability'],
          onSelected: (value) => setState(() {
            _availabilityController.text = value;
            _legacyAvailability = null;
            if (value != 'Available from a specific date') {
              _availableFrom = null;
            }
            _fieldErrors.remove('availability');
          }),
        ),
        if (_availability == 'Available from a specific date') ...<Widget>[
          const SizedBox(height: 15),
          _dateField(),
        ],
        const SizedBox(height: 15),
        _buildTextField(
          label: 'Rental deposit (RM)',
          controller: _depositController,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          hint: 'e.g. 8400',
          error: _fieldErrors['rental_deposit_myr'],
        ),
        const SizedBox(height: 15),
        _fieldPair(
          _buildSelectField(
            label: 'Land tenure',
            value: _tenure ?? '',
            hint: 'Select tenure',
            options: propertyTenureOptions,
            searchable: false,
            error: _fieldErrors['tenure'],
            onSelected: (value) => setState(() => _tenure = value),
          ),
          _buildSelectField(
            label: 'Property title type',
            value: _titleType ?? '',
            hint: 'Select title type',
            options: propertyTitleTypeOptions,
            searchable: false,
            error: _fieldErrors['title_type'],
            onSelected: (value) => setState(() => _titleType = value),
          ),
        ),
        const SizedBox(height: 10),
        _buildInfoNotice(
          'Freehold or title-type selections are owner-provided information, not legal ownership verification.',
        ),
        const SizedBox(height: 22),
        const Divider(height: 1, color: Color(0xFFEDEFF3)),
        const SizedBox(height: 18),
        const AddPropertySectionHeader(
          title: 'Property address',
          meta: '4 required',
          subtitle:
              'Use the exact unit address so the map and Agent inspection match.',
        ),
        const SizedBox(height: 14),
        _buildTextField(
          label: 'Street address',
          controller: _addressController,
          requiredField: true,
          hint: 'Building name, unit number and street.',
          helper:
              'You can paste the full Malaysian address and the app will split '
              'it when it recognises the location.',
          maxLines: 3,
          error: _fieldErrors['address'],
          onChanged: _onAddressChanged,
        ),
        const SizedBox(height: 15),
        _buildSelectField(
          label: 'State / federal territory',
          value: _stateName,
          hint: 'Select a state',
          options: MalaysiaLocations.stateNames,
          searchable: true,
          requiredField: true,
          error: _fieldErrors['state'],
          onSelected: _onStateChanged,
        ),
        const SizedBox(height: 15),
        _fieldPair(
          _buildSelectField(
            label: 'City / township',
            value: _district,
            hint: _stateName.isEmpty
                ? 'Select a state first'
                : 'Search cities in $_stateName',
            options: cityOptions,
            enabled: _stateName.isNotEmpty,
            requiredField: true,
            helper: _stateName.isEmpty
                ? null
                : 'Depends on the selected state.',
            error: _fieldErrors['city'],
            onSelected: _onCityChanged,
          ),
          _buildSelectField(
            label: 'Postcode',
            value: _postcode,
            hint: _district.isEmpty
                ? 'Select a city first'
                : 'Search postcodes for $_district',
            options: postcodeOptions,
            enabled: _district.isNotEmpty,
            requiredField: true,
            helper: _district.isEmpty
                ? 'Depends on the selected city.'
                : '${postcodeOptions.length} postcode(s) listed.',
            error: _fieldErrors['postcode'],
            onSelected: _onPostcodeChanged,
          ),
        ),
        const SizedBox(height: 14),
        _addressPreviewPanel(),
        const SizedBox(height: 12),
        _buildInfoNotice(
          'Your address is checked through the existing server workflow. '
          'Saving confirms the located address; its signed evidence is sent '
          'with the final save so the stored coordinates cannot drift.',
        ),
      ],
    );
  }

  Widget _rentalRateSummary() {
    final rent = double.tryParse(_monthlyRent);
    final area = double.tryParse(_builtUpArea);
    final psf = rent != null && area != null && area > 0 ? rent / area : null;
    return AddPropertyInfoRow(
      label: 'Estimated rent per sq ft',
      value: psf == null
          ? 'Add rent and area'
          : 'RM ${psf.toStringAsFixed(2)} / sq ft',
    );
  }

  Widget _dateField({bool enabled = true}) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      _fieldLabel('Available-from date', requiredField: true),
      const SizedBox(height: 7),
      SizedBox(
        height: 50,
        child: OutlinedButton.icon(
          onPressed: _editable && enabled ? _pickAvailableDate : null,
          icon: const Icon(Icons.calendar_today_outlined, size: 18),
          label: Text(
            _availableFrom == null
                ? 'Choose a date'
                : MaterialLocalizations.of(
                    context,
                  ).formatMediumDate(_availableFrom!),
          ),
          style: OutlinedButton.styleFrom(
            alignment: Alignment.centerLeft,
            foregroundColor: _ink,
            side: BorderSide(
              color: _fieldErrors['available_from'] == null
                  ? _border
                  : _errorBorder,
            ),
          ),
        ),
      ),
      if (_fieldErrors['available_from'] != null) ...[
        const SizedBox(height: 6),
        _buildFieldError(_fieldErrors['available_from']!),
      ],
    ],
  );

  Future<void> _pickAvailableDate() async {
    final today = DateUtils.dateOnly(DateTime.now());
    final picked = await showDatePicker(
      context: context,
      initialDate: _availableFrom ?? today,
      firstDate: today,
      lastDate: DateTime(today.year + 5),
    );
    if (!mounted || picked == null) return;
    setState(() {
      _availableFrom = picked;
      _fieldErrors.remove('available_from');
    });
  }

  void _onAddressChanged(String value) {
    // A pasted full address is split into the four fields the verifier needs.
    // Controller writes do not re-fire TextField.onChanged, so this runs once
    // per user edit and cannot recurse.
    final split = _splitPastedAddress(value);
    if (split != null &&
        (split.street != value ||
            _stateName != split.state ||
            _district != split.city ||
            _postcode != split.postcode)) {
      setState(() {
        _addressController.text = split.street;
        _stateController.text = split.state;
        _districtController.text = split.city;
        _postcodeController.text = split.postcode;
        _fieldErrors.remove('address');
        _fieldErrors.remove('state');
        _fieldErrors.remove('city');
        _fieldErrors.remove('postcode');
        _validationMessage = null;
      });
      _onAddressFieldsChanged();
      return;
    }
    final removedError = _fieldErrors.remove('address') != null;
    if (removedError || _validationMessage != null) {
      setState(() => _validationMessage = null);
    }
    _onAddressFieldsChanged();
  }

  // ---------------------------------------------------------------------------
  // Automatic address preview + location confirmation
  // ---------------------------------------------------------------------------

  (String, String, String, String) get _currentAddressKey =>
      (_address, _district, _stateName, _postcode);

  bool get _addressComplete =>
      PropertyFormRules.addressError(_address) == null &&
      _address.length <= 300 &&
      MalaysiaLocations.stateNames.contains(_stateName) &&
      MalaysiaLocations.citiesFor(_stateName).contains(_district) &&
      MalaysiaLocations.postcodesFor(_stateName, _district).contains(_postcode);

  bool get _previewFresh => _previewExpiresAt?.isAfter(DateTime.now()) == true;

  /// The final Save step is the only confirmation the owner performs. A
  /// freshly located preview already carries a signed token bound to the exact
  /// current address, so no intermediate "Confirm location" tap is required.
  /// A previously saved verified row keeps its token-less confirmation.
  String? get _effectiveConfirmationToken {
    if (_confirmedKey == _currentAddressKey &&
        _confirmedToken != null &&
        _previewFresh) {
      return _confirmedToken;
    }
    if (!_previewFresh || _lastRequestedKey != _currentAddressKey) return null;
    return _addressPreview?.confirmation?.token;
  }

  bool get _confirmationCurrent {
    if (_confirmedKey == _currentAddressKey && _confirmedToken == null) {
      return true;
    }
    return _effectiveConfirmationToken != null;
  }

  void _onAddressFieldsChanged() {
    final key = _currentAddressKey;
    if (_previewAddressKey == key || _confirmedKey == key) return;
    _previewTimer?.cancel();
    ++_previewSeq;
    setState(() {
      _previewAddressKey = key;
      _lastRequestedKey = null;
      _previewExpiresAt = null;
      _addressPreview = null;
      _previewPending = false;
      _previewError = null;
      _confirmedToken = null;
      _confirmedKey = null;
      _confirmedLabel = null;
    });
    if (_live && _editable && _addressComplete) {
      _previewTimer = Timer(const Duration(milliseconds: 800), () {
        unawaited(_runPreview(key));
      });
    }
  }

  Future<void> _runPreview(
    (String, String, String, String) key, {
    bool forceRefresh = false,
  }) async {
    if (!mounted ||
        !_live ||
        !_editable ||
        !_addressComplete ||
        key != _currentAddressKey ||
        _previewPending) {
      return;
    }
    _previewTimer?.cancel();
    final seq = ++_previewSeq;
    final startedAt = DateTime.now();
    setState(() {
      _lastRequestedKey = key;
      _previewAddressKey = key;
      _previewPending = true;
      _previewError = null;
      _addressPreview = null;
      _previewExpiresAt = null;
      _confirmedToken = null;
      _confirmedKey = null;
      _confirmedLabel = null;
    });
    try {
      final preview = await ServiceLocator.ownerListings.previewAddress(
        address: key.$1,
        city: key.$2,
        state: key.$3,
        postcode: key.$4,
        forceRefresh: forceRefresh,
      );
      if (!mounted || seq != _previewSeq || key != _currentAddressKey) return;
      setState(() {
        _previewPending = false;
        _addressPreview = preview;
        _previewExpiresAt = startedAt.add(
          Duration(seconds: preview.confirmation?.expiresInSeconds ?? 0),
        );
      });
    } on Object catch (error) {
      if (!mounted || seq != _previewSeq || key != _currentAddressKey) return;
      setState(() {
        _previewPending = false;
        _previewError = _readableError(
          error,
          fallback:
              'Could not verify this address. Retry or save an unverified draft.',
        );
      });
    }
  }

  Widget _addressPreviewPanel({bool compact = false}) {
    final preview = _addressPreview;
    final savedConfirmation =
        _confirmedKey == _currentAddressKey && _confirmedToken == null;
    // `confirmable` means the server returned coordinates plus a signed token
    // bound to this exact address — true for precise Google matches and the
    // approximate Nominatim fallback. Final Save is the only confirmation.
    final located = preview?.confirmable == true && _previewFresh;
    final failed =
        _previewError != null ||
        preview?.matchClass == AddressMatchClass.notFound ||
        preview?.matchClass == AddressMatchClass.serviceUnavailable ||
        (preview?.isPrecise == true && preview?.confirmable != true);
    final status = switch ((
      _addressComplete,
      _previewPending,
      savedConfirmation,
      located,
      failed,
      preview,
    )) {
      (false, _, _, _, _, _) => 'Complete all address fields.',
      (_, true, _, _, _, _) => 'Verifying your address…',
      (_, _, true, _, _, _) => 'Address verified',
      (_, _, _, true, _, final result?)
          when result.matchClass == AddressMatchClass.ambiguous =>
        'Location found, but address details differ. Check the map and postcode.',
      (_, _, _, true, _, final result?)
          when result.matchClass == AddressMatchClass.approximate =>
        'Approximate location found. Check that the map shows your property.',
      (_, _, _, true, _, _) =>
        'Address located. It will be confirmed when you save.',
      (_, _, _, _, _, final result?)
          when result.matchClass == AddressMatchClass.serviceUnavailable =>
        'Address service temporarily unavailable. Try again shortly.',
      (_, _, _, _, _, final result?)
          when result.matchClass == AddressMatchClass.notFound =>
        'Could not locate this address. Check the street and building details.',
      (_, _, _, _, true, _) => 'Unable to verify address.',
      (_, _, _, _, _, final result?) when !result.confirmable =>
        'Please provide a more specific address.',
      (_, _, _, _, _, final result?) when result.confirmable =>
        'Address verification expired. Verify again.',
      _ =>
        _live
            ? 'Ready to verify address.'
            : 'Address verification requires a connection to SiteWise.',
    };
    return AddressPreviewPanel(
      status: status,
      preview: located || savedConfirmation ? preview : null,
      pending: _previewPending,
      verified:
          savedConfirmation ||
          (located && preview?.matchClass == AddressMatchClass.precise),
      locationAvailable: located || savedConfirmation,
      confirmed: savedConfirmation,
      formattedAddress: savedConfirmation
          ? _confirmedLabel
          : located
          ? preview?.formattedAddress
          : null,
      errorText:
          _previewError ??
          (preview != null &&
                  (failed || preview.matchClass == AddressMatchClass.ambiguous)
              ? preview.notes.join(' ')
              : null),
      onVerify:
          _live &&
              _editable &&
              _addressComplete &&
              !_saving &&
              !_previewPending &&
              !savedConfirmation &&
              !(located && preview?.matchClass == AddressMatchClass.precise)
          ? () => unawaited(
              _runPreview(
                _currentAddressKey,
                forceRefresh: _lastRequestedKey == _currentAddressKey,
              ),
            )
          : null,
      retry: _lastRequestedKey != null,
      mapHeight: compact ? 104 : 160,
    );
  }

  /// A tappable field that opens a searchable option sheet.
  ///
  /// Used for the dependent State -> City -> Postcode chain: the option list is
  /// always the dataset list for the current parent selection, so an
  /// incompatible value can never be entered in the first place.
  Widget _buildSelectField({
    required String label,
    required String value,
    required String hint,
    required List<String> options,
    required ValueChanged<String> onSelected,
    bool requiredField = false,
    bool showOptional = true,
    bool enabled = true,
    bool searchable = true,
    String? helper,
    String? error,
  }) {
    final hasValue = value.isNotEmpty;
    final canOpen = _editable && enabled && options.isNotEmpty;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        AddPropertyFieldLabel(
          label: label,
          required: requiredField,
          showOptional: showOptional,
        ),
        const SizedBox(height: 6),
        InkWell(
          onTap: canOpen
              ? () => _openOptionPicker(
                  title: label,
                  options: options,
                  selected: value,
                  onSelected: onSelected,
                )
              : null,
          borderRadius: BorderRadius.circular(12),
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 13),
            decoration: BoxDecoration(
              color: canOpen
                  ? const Color(0xFFFCFDFF)
                  : const Color(0xFFF3F5F8),
              border: Border.all(
                color: error == null ? const Color(0xFFDCE2EC) : _errorBorder,
              ),
              borderRadius: BorderRadius.circular(12),
            ),
            child: Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    hasValue ? value : hint,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      color: hasValue ? _ink : const Color(0xFF8A94A6),
                      fontSize: 13.5,
                      fontWeight: hasValue ? FontWeight.w600 : FontWeight.w400,
                    ),
                  ),
                ),
                Icon(
                  searchable ? Icons.search_rounded : Icons.expand_more_rounded,
                  size: 18,
                  color: canOpen ? _muted : const Color(0xFFA9B4C2),
                ),
              ],
            ),
          ),
        ),
        if (helper != null && error == null) ...<Widget>[
          const SizedBox(height: 5),
          Text(
            helper,
            style: const TextStyle(
              color: Color(0xFF6B7A90),
              fontSize: 10.5,
              height: 1.45,
            ),
          ),
        ],
        if (error != null) ...<Widget>[
          const SizedBox(height: 5),
          _buildFieldError(error),
        ],
      ],
    );
  }

  Future<void> _openOptionPicker({
    required String title,
    required List<String> options,
    required String selected,
    required ValueChanged<String> onSelected,
  }) async {
    final picked = await showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.white,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(18)),
      ),
      builder: (sheetContext) =>
          _OptionSheet(title: title, options: options, selected: selected),
    );
    if (!mounted || picked == null) return;
    onSelected(picked);
  }

  Widget _buildOwnershipEvidenceSection() {
    final uploaded = _ownershipDocumentId != null;
    final fileName =
        _ownershipUploadedName ??
        _ownershipProofFile?.name ??
        'Ownership proof';
    final lower = fileName.toLowerCase();
    final kind = lower.endsWith('.pdf')
        ? 'PDF'
        : lower.endsWith('.png')
        ? 'PNG'
        : 'JPG';
    final sizeLabel = _ownershipProofBytes == null
        ? null
        : _formatBytes(_ownershipProofBytes!);
    final status = _ownershipUploadStatus;
    final failed = status != null && status.startsWith('Upload failed');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        AddPropertySectionHeader(
          title: 'Ownership evidence',
          meta: '1 required',
          subtitle: 'Required before an Agent inspection can be requested.',
        ),
        const SizedBox(height: 12),
        Container(
          padding: const EdgeInsets.fromLTRB(12, 12, 12, 6),
          decoration: BoxDecoration(
            color: Colors.white,
            border: Border.all(
              color: _fieldErrors['ownership_proof'] == null
                  ? const Color(0xFFDCE2EC)
                  : _errorBorder,
            ),
            borderRadius: BorderRadius.circular(14),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Container(
                    width: 34,
                    height: 34,
                    decoration: BoxDecoration(
                      color: const Color(0xFFEAF7F0),
                      borderRadius: BorderRadius.circular(9),
                    ),
                    child: Icon(
                      uploaded
                          ? Icons.description_outlined
                          : Icons.upload_file_outlined,
                      size: 17,
                      color: _green,
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          uploaded || _ownershipProofFile != null
                              ? fileName
                              : 'No document selected',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            color: _ink,
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          <String>[
                            ?sizeLabel,
                            kind,
                            if (_uploadingOwnershipProof) 'uploading',
                          ].join(' · '),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(color: _muted, fontSize: 10),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
              if (_uploadingOwnershipProof) ...<Widget>[
                const SizedBox(height: 10),
                ClipRRect(
                  borderRadius: BorderRadius.circular(4),
                  child: const LinearProgressIndicator(
                    minHeight: 5,
                    backgroundColor: Color(0xFFE7EAF0),
                  ),
                ),
                const SizedBox(height: 6),
                Row(
                  children: const <Widget>[
                    Expanded(
                      child: Text(
                        'Private document',
                        style: TextStyle(color: _muted, fontSize: 10),
                      ),
                    ),
                  ],
                ),
              ],
              if (status != null && !_uploadingOwnershipProof) ...<Widget>[
                const SizedBox(height: 9),
                const Divider(height: 1, color: Color(0xFFEDEFF3)),
                const SizedBox(height: 9),
                Row(
                  children: <Widget>[
                    Icon(
                      failed
                          ? Icons.error_outline_rounded
                          : Icons.check_circle_outline_rounded,
                      size: 13,
                      color: failed ? _errorInk : _green,
                    ),
                    const SizedBox(width: 5),
                    Expanded(
                      child: Text(
                        status,
                        style: TextStyle(
                          color: failed ? _errorInk : _green,
                          fontSize: 11,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 4),
              ],
              if (uploaded)
                Row(
                  mainAxisAlignment: MainAxisAlignment.end,
                  children: <Widget>[
                    TextButton(
                      onPressed: _previewUploadedOwnershipProof,
                      style: TextButton.styleFrom(
                        minimumSize: const Size(0, 36),
                        foregroundColor: _brandStrong,
                      ),
                      child: const Text(
                        'View',
                        style: TextStyle(
                          fontSize: 11.5,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                    TextButton(
                      onPressed: _uploadingOwnershipProof
                          ? null
                          : _chooseOwnershipProof,
                      style: TextButton.styleFrom(
                        minimumSize: const Size(0, 36),
                        foregroundColor: const Color(0xFFB42318),
                      ),
                      child: const Text(
                        'Replace',
                        style: TextStyle(
                          fontSize: 11.5,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                  ],
                )
              else
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: <Widget>[
                      OutlinedButton.icon(
                        onPressed: _uploadingOwnershipProof
                            ? null
                            : _chooseOwnershipProof,
                        icon: const Icon(Icons.attach_file_rounded, size: 17),
                        label: Text(
                          _ownershipProofFile == null
                              ? 'Choose document'
                              : 'Choose another',
                        ),
                        style: OutlinedButton.styleFrom(
                          minimumSize: const Size(0, 42),
                          foregroundColor: _ink,
                          side: const BorderSide(color: Color(0xFFDCE2EC)),
                          shape: RoundedRectangleBorder(
                            borderRadius: BorderRadius.circular(11),
                          ),
                        ),
                      ),
                      FilledButton(
                        onPressed:
                            _uploadingOwnershipProof ||
                                _ownershipProofFile == null
                            ? null
                            : () => unawaited(_uploadOwnershipProofToServer()),
                        style: FilledButton.styleFrom(
                          backgroundColor: _brand,
                          foregroundColor: Colors.white,
                          minimumSize: const Size(0, 42),
                          shape: RoundedRectangleBorder(
                            borderRadius: BorderRadius.circular(11),
                          ),
                        ),
                        child: Text(
                          _uploadingOwnershipProof ? 'Uploading…' : 'Upload',
                          style: const TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
            ],
          ),
        ),
        if (_fieldErrors['ownership_proof'] case final error?) ...<Widget>[
          const SizedBox(height: 6),
          _buildFieldError(error),
        ],
        const SizedBox(height: 12),
        _buildInfoNotice(
          'Private to the assigned Agent. Current picker: PDF, JPG or PNG. '
          'Ownership documents are not published with the listing.',
        ),
      ],
    );
  }

  Future<void> _previewUploadedOwnershipProof() async {
    final documentId = _ownershipDocumentId;
    if (documentId == null) return;
    try {
      final bytes = await ServiceLocator.propertyVerification.downloadDocument(
        documentId,
      );
      if (!mounted) return;
      final name = (_ownershipUploadedName ?? '').toLowerCase();
      final image =
          name.endsWith('.png') ||
          name.endsWith('.jpg') ||
          name.endsWith('.jpeg');
      await showDialog<void>(
        context: context,
        builder: (dialogContext) => AlertDialog(
          title: Text(_ownershipUploadedName ?? 'Ownership proof'),
          content: SizedBox(
            width: double.maxFinite,
            child: bytes.isEmpty
                ? const Text('The stored file is empty.')
                : image
                ? Image.memory(Uint8List.fromList(bytes))
                : Text('Private document downloaded (${bytes.length} bytes).'),
          ),
          actions: <Widget>[
            TextButton(
              onPressed: () => Navigator.of(dialogContext).pop(),
              child: const Text('Close'),
            ),
          ],
        ),
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              readableFailure(
                e,
                fallback: 'The ownership proof could not be opened.',
              ),
            ),
          ),
        );
      }
    }
  }

  Widget _buildReview() {
    final floorLabel = <String>[
      if ((_floorDescription ?? '').isNotEmpty) _floorDescription!,
      if (_floorLevel.isNotEmpty) 'Floor $_floorLevel',
    ].join(' · ');
    final areaLabel = <String>[
      if (_district.isNotEmpty) _district,
      if (_postcode.isNotEmpty) _postcode,
    ].join(', ');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        // Ownership evidence and the inspection request stay in the Owner
        // workflow: the Agent correction path reviews the four listing groups
        // only, exactly as the approved design shows.
        if (!_isAgentEdit) ...<Widget>[
          _buildOwnershipEvidenceSection(),
          const SizedBox(height: 20),
          const Divider(height: 1, color: Color(0xFFEDEFF3)),
          const SizedBox(height: 18),
        ],
        AddPropertySectionHeader(
          title: _isAgentEdit ? 'Review corrections' : 'Review listing',
          meta: '4 groups',
          subtitle: _isAgentEdit
              ? 'Check every changed fact before saving the corrected draft.'
              : 'Check the package before selecting an Agent.',
        ),
        const SizedBox(height: 16),
        AddPropertyReviewGroup(
          title: 'Property',
          editEnabled: !_saving,
          onEdit: () => _editStep(1),
          rows: <AddPropertyReviewRow>[
            AddPropertyReviewRow(
              label: 'Title',
              value: _display(_propertyName),
            ),
            AddPropertyReviewRow(label: 'Type', value: _display(_propertyType)),
            AddPropertyReviewRow(
              label: 'Built-up',
              value: _builtUpArea.isEmpty
                  ? 'Not provided'
                  : '$_builtUpArea sq ft',
            ),
            AddPropertyReviewRow(
              label: 'Floor',
              value: floorLabel.isEmpty ? 'Not provided' : floorLabel,
            ),
            AddPropertyReviewRow(
              label: 'Unit position',
              value: _display(_unitPosition ?? ''),
            ),
            AddPropertyReviewRow(
              label: 'Furnishing',
              value: _display(_furnishing ?? ''),
            ),
            AddPropertyReviewRow(
              label: 'Parking',
              value: _display(_parkingChoice ?? ''),
            ),
          ],
        ),
        const SizedBox(height: 18),
        AddPropertyReviewGroup(
          title: 'Rental & extras',
          editEnabled: !_saving,
          onEdit: () => _editStep(2),
          rows: <AddPropertyReviewRow>[
            AddPropertyReviewRow(
              label: 'Monthly rent',
              value: _monthlyRent.isEmpty ? 'Not provided' : 'RM $_monthlyRent',
            ),
            AddPropertyReviewRow(
              label: 'Rate per sq ft',
              value: _rentalPerSqftLabel,
            ),
            AddPropertyReviewRow(
              label: 'Period',
              value: _leaseChoice == 'Other duration' && _leaseMonths.isNotEmpty
                  ? 'Other duration — $_leaseMonths months'
                  : _display(_leaseChoice ?? ''),
            ),
            AddPropertyReviewRow(
              label: 'Availability',
              value: _display(
                _availability.isEmpty
                    ? (_legacyAvailability ?? '')
                    : _availability,
              ),
            ),
            if (_availableFrom != null)
              AddPropertyReviewRow(
                label: 'Available from',
                value: MaterialLocalizations.of(
                  context,
                ).formatMediumDate(_availableFrom!),
              ),
            AddPropertyReviewRow(
              label: 'Deposit',
              value: _deposit.isEmpty ? 'Not provided' : 'RM $_deposit',
            ),
            AddPropertyReviewRow(
              label: 'Frontage',
              value: _frontage.isEmpty ? 'Not provided' : '$_frontage ft',
            ),
            AddPropertyReviewRow(
              label: 'Tenure',
              value: _display(_tenure ?? ''),
            ),
            AddPropertyReviewRow(
              label: 'Title type',
              value: _display(_titleType ?? ''),
            ),
          ],
        ),
        const SizedBox(height: 18),
        AddPropertyReviewGroup(
          title: 'Address',
          editEnabled: !_saving,
          onEdit: () => _editStep(2),
          rows: <AddPropertyReviewRow>[
            AddPropertyReviewRow(label: 'Street', value: _display(_address)),
            AddPropertyReviewRow(
              label: 'Area',
              value: areaLabel.isEmpty ? 'Not provided' : areaLabel,
            ),
            AddPropertyReviewRow(label: 'State', value: _display(_stateName)),
            AddPropertyReviewRow(
              label: 'Verification',
              value: _addressVerificationLabel,
            ),
          ],
        ),
        const SizedBox(height: 10),
        _addressPreviewPanel(compact: true),
        const SizedBox(height: 18),
        _buildReviewPhotoGroup(),
        const SizedBox(height: 14),
        _buildInfoNotice(
          _isAgentEdit
              ? 'Agent corrections are limited to the server-approved editable '
                    'fields.'
              : 'Review the details and confirmed map location. The property '
                    'stays unpublished while the Agent completes the inspection '
                    'and the Administrator reviews it.',
        ),
      ],
    );
  }

  String get _addressVerificationLabel {
    if (_confirmationCurrent) return 'Verified and confirmed';
    if (_addressPreview?.confirmable == true && _previewFresh) {
      return 'Located — confirmed on save';
    }
    if (_previewPending) return 'Verifying';
    if (_previewError != null) return 'Verification failed';
    return 'Not verified';
  }

  Widget _buildReviewPhotoGroup() {
    final photos = _savedOwnerPhotos;
    final cover =
        photos.where((row) => row['is_primary'] == true).firstOrNull ??
        photos.firstOrNull;
    final queued = _ownerPhotoQueue.firstOrNull;
    final name = cover == null
        ? queued?.name
        : _savedPhotoName(cover) ?? 'Cover photo';
    final bytes = cover == null
        ? queued?.bytes.length
        : _savedPhotoBytes(cover);
    final meta = <String>[
      if (cover != null)
        'Cover photo uploaded'
      else if (queued != null)
        'Ready to upload',
      if (bytes != null) _formatBytes(bytes),
    ].join(' · ');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        AddPropertyReviewGroup(
          title: 'Property photo',
          editEnabled: !_saving,
          onEdit: () => _editStep(3),
          rows: const <AddPropertyReviewRow>[],
        ),
        if (cover != null || queued != null)
          Row(
            children: <Widget>[
              ClipRRect(
                borderRadius: BorderRadius.circular(7),
                child: SizedBox(
                  width: 54,
                  height: 42,
                  child: cover != null
                      ? Image.network(
                          '${cover['url'] ?? ''}',
                          fit: BoxFit.cover,
                          errorBuilder: (_, _, _) => const ColoredBox(
                            color: Color(0xFFF2F4F7),
                            child: Icon(Icons.broken_image_outlined, size: 16),
                          ),
                        )
                      : Image.memory(queued!.bytes, fit: BoxFit.cover),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      name ?? 'Cover photo',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        color: _ink,
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      meta,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(color: _muted, fontSize: 10.5),
                    ),
                  ],
                ),
              ),
            ],
          )
        else
          const Text(
            'No property photo selected yet.',
            style: TextStyle(color: _muted, fontSize: 11.5),
          ),
      ],
    );
  }

  String get _rentalPerSqftLabel {
    final rent = double.tryParse(_monthlyRent);
    final area = double.tryParse(_builtUpArea);
    if (rent == null || area == null || area <= 0) return 'Not derivable';
    return 'RM ${(rent / area).toStringAsFixed(2)} / sq ft';
  }

  Widget _buildServerBanner(String message, {required bool success}) {
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: success ? const Color(0xFFEAF8F0) : const Color(0xFFFFF0F0),
        border: Border.all(
          color: success ? const Color(0xFFB4E4CB) : const Color(0xFFF1B8B8),
        ),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Icon(
            success
                ? Icons.check_circle_outline_rounded
                : Icons.error_outline_rounded,
            color: success ? const Color(0xFF087443) : const Color(0xFF991B1B),
            size: 17,
          ),
          const SizedBox(width: 9),
          Expanded(
            child: Text(
              message,
              style: TextStyle(
                color: success
                    ? const Color(0xFF0A5B36)
                    : const Color(0xFF991B1B),
                fontSize: 11,
                height: 1.5,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildTextField({
    required String label,
    required TextEditingController controller,
    bool requiredField = false,
    bool showOptional = true,
    bool enabled = true,
    TextInputType? keyboardType,
    String? hint,
    String? helper,
    String? error,
    int maxLines = 1,
    ValueChanged<String>? onChanged,
  }) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        AddPropertyFieldLabel(
          label: label,
          required: requiredField,
          showOptional: showOptional,
        ),
        const SizedBox(height: 6),
        TextField(
          controller: controller,
          keyboardType: keyboardType,
          maxLines: maxLines,
          // The scaffold already keeps the scroll viewport above the keyboard.
          scrollPadding: const EdgeInsets.all(20),
          enabled: _editable && enabled,
          onChanged: onChanged ?? _onTextChanged,
          style: const TextStyle(color: _ink, fontSize: 13.5),
          decoration: addPropertyFieldDecoration(
            hint: hint,
            error: error,
            enabled: _editable && enabled,
          ),
        ),
        if (helper != null && error == null) ...<Widget>[
          const SizedBox(height: 5),
          Text(
            helper,
            style: const TextStyle(
              color: Color(0xFF6B7A90),
              fontSize: 10.5,
              height: 1.45,
            ),
          ),
        ],
        if (error != null) ...<Widget>[
          const SizedBox(height: 5),
          _buildFieldError(error),
        ],
      ],
    );
  }

  Widget _buildFieldError(String message) =>
      AddPropertyFieldError(message: message);

  Widget _fieldLabel(
    String text, {
    bool requiredField = false,
    bool showOptional = true,
  }) => AddPropertyFieldLabel(
    label: text,
    required: requiredField,
    showOptional: showOptional,
  );

  Widget _buildInfoNotice(
    String message, {
    AddPropertyNoticeTone tone = AddPropertyNoticeTone.info,
  }) => AddPropertyNotice(message: message, tone: tone);

  Widget _buildValidationMessage(String message) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(11),
      decoration: BoxDecoration(
        color: const Color(0xFFFFF0F0),
        border: Border.all(color: const Color(0xFFF1B8B8)),
        borderRadius: BorderRadius.circular(10),
      ),
      child: Text(
        message,
        style: const TextStyle(
          color: Color(0xFF991B1B),
          fontSize: 11,
          fontWeight: FontWeight.w700,
        ),
      ),
    );
  }
}

/// Searchable single-select sheet used by the State / City / Postcode fields.
///
/// The list always comes from the Malaysian postcode dataset in Shared Logic,
/// so the owner can only pick a value that actually exists for the parent
/// selection — the free-text path that produced mismatched state/postcode pairs
/// is gone.
class _OptionSheet extends StatefulWidget {
  const _OptionSheet({
    required this.title,
    required this.options,
    required this.selected,
  });

  final String title;
  final List<String> options;
  final String selected;

  @override
  State<_OptionSheet> createState() => _OptionSheetState();
}

class _OptionSheetState extends State<_OptionSheet> {
  static const Color _ink = SitewiseM3.ink;
  static const Color _muted = SitewiseM3.muted;
  static const Color _brand = SitewiseColors.action;

  static const int _maxVisibleOptions = 100;
  static const Duration _searchDebounceDuration = Duration(milliseconds: 120);

  final TextEditingController _filter = TextEditingController();
  Timer? _searchTimer;
  late final List<String> _lowercaseOptions;
  List<String> _visible = const <String>[];
  bool _showNarrowHint = false;

  List<String> _initialOptions() {
    // Preserve the selected entry even when it lies after the first 100.
    final result = <String>[];
    if (widget.selected.isNotEmpty &&
        widget.options.contains(widget.selected)) {
      result.add(widget.selected);
    }
    for (final option in widget.options) {
      if (option == widget.selected) continue;
      if (result.length == _maxVisibleOptions) break;
      result.add(option);
    }
    return result;
  }

  @override
  void initState() {
    super.initState();
    // Lowercasing all locations on every keystroke can freeze low-end devices.
    // Compute once, and render no more than 100 list tiles per search.
    _lowercaseOptions = widget.options
        .map((option) => option.toLowerCase())
        .toList(growable: false);
    _visible = _initialOptions();
    _showNarrowHint = widget.options.length > _maxVisibleOptions;
  }

  @override
  void dispose() {
    _searchTimer?.cancel();
    _filter.dispose();
    super.dispose();
  }

  void _applyFilter(String query) {
    _searchTimer?.cancel();
    final needle = query.trim().toLowerCase();
    if (needle.isEmpty) {
      setState(() {
        _visible = _initialOptions();
        _showNarrowHint = widget.options.length > _maxVisibleOptions;
      });
      return;
    }

    _searchTimer = Timer(_searchDebounceDuration, () {
      if (!mounted) return;
      final matches = <String>[];
      var hasMore = false;
      for (var i = 0; i < _lowercaseOptions.length; i++) {
        if (!_lowercaseOptions[i].contains(needle)) continue;
        if (matches.length == _maxVisibleOptions) {
          hasMore = true;
          break;
        }
        matches.add(widget.options[i]);
      }
      if (!mounted) return;
      setState(() {
        _visible = matches;
        _showNarrowHint = hasMore;
      });
    });
  }

  @override
  Widget build(BuildContext context) {
    // Reserve keyboard space *before* determining sheet height. Previously,
    // a 68%-screen sheet PLUS the keyboard inset caused repeated constraint
    // and viewport churn (and occasional overflow on smaller devices).
    final keyboardInset = MediaQuery.viewInsetsOf(context).bottom;
    final screenHeight = MediaQuery.sizeOf(context).height;
    final topPadding = MediaQuery.paddingOf(context).top;
    final availableHeight = (screenHeight - keyboardInset - topPadding).clamp(
      0.0,
      screenHeight,
    );
    final height = availableHeight * (keyboardInset > 0 ? 0.92 : 0.68);
    return Padding(
      padding: EdgeInsets.only(bottom: keyboardInset),
      child: SafeArea(
        top: false,
        child: SizedBox(
          height: height,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              const SizedBox(height: 9),
              Center(
                child: Container(
                  width: 38,
                  height: 4,
                  decoration: BoxDecoration(
                    color: const Color(0xFFD8DFE9),
                    borderRadius: BorderRadius.circular(2),
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(18, 12, 18, 4),
                child: Text(
                  widget.title,
                  style: const TextStyle(
                    color: _ink,
                    fontSize: 14,
                    fontWeight: FontWeight.w900,
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(18, 6, 18, 8),
                child: TextField(
                  controller: _filter,
                  autofocus: false,
                  onChanged: _applyFilter,
                  style: const TextStyle(color: _ink, fontSize: 13),
                  decoration: InputDecoration(
                    isDense: true,
                    filled: true,
                    fillColor: const Color(0xFFF6F8FC),
                    prefixIcon: const Icon(
                      Icons.search_rounded,
                      size: 18,
                      color: _muted,
                    ),
                    hintText: 'Search ${widget.title.toLowerCase()}',
                    hintStyle: const TextStyle(
                      color: Color(0xFF7A8798),
                      fontSize: 12,
                    ),
                    contentPadding: const EdgeInsets.symmetric(vertical: 12),
                    border: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(10),
                      borderSide: const BorderSide(color: Color(0xFFD5DDE9)),
                    ),
                    enabledBorder: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(10),
                      borderSide: const BorderSide(color: Color(0xFFD5DDE9)),
                    ),
                    focusedBorder: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(10),
                      borderSide: const BorderSide(color: _brand, width: 1.5),
                    ),
                  ),
                ),
              ),
              if (_showNarrowHint)
                const Padding(
                  padding: EdgeInsets.symmetric(horizontal: 18, vertical: 4),
                  child: Text(
                    'Showing the first 100 options. Type more to narrow your search.',
                    style: TextStyle(color: _muted, fontSize: 11),
                  ),
                ),
              Expanded(
                child: _visible.isEmpty
                    ? Center(
                        child: Text(
                          'No match for "${_filter.text.trim()}"',
                          style: const TextStyle(color: _muted, fontSize: 12),
                        ),
                      )
                    : ListView.separated(
                        itemCount: _visible.length,
                        separatorBuilder: (_, _) =>
                            const Divider(height: 1, color: Color(0xFFEFF2F7)),
                        itemBuilder: (context, index) {
                          final option = _visible[index];
                          final selected = option == widget.selected;
                          return ListTile(
                            dense: true,
                            title: Text(
                              option,
                              style: TextStyle(
                                color: selected ? _brand : _ink,
                                fontSize: 13,
                                fontWeight: selected
                                    ? FontWeight.w800
                                    : FontWeight.w500,
                              ),
                            ),
                            trailing: selected
                                ? const Icon(
                                    Icons.check_rounded,
                                    size: 18,
                                    color: _brand,
                                  )
                                : null,
                            onTap: () => Navigator.of(context).pop(option),
                          );
                        },
                      ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
