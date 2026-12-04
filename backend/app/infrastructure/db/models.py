"""Import every ORM model so all foreign-key targets share Base.metadata."""

import app.ai_platform.models as _ai_platform_models  # noqa: F401
import app.files.models as _files_models  # noqa: F401
import app.identity.models as _identity_models  # noqa: F401
import app.projects.models as _projects_models  # noqa: F401
import app.requirements.models as _requirements_models  # noqa: F401
import app.test_points.models as _test_points_models  # noqa: F401
import app.test_cases.models as _test_cases_models  # noqa: F401
