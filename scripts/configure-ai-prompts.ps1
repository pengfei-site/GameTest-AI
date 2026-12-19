[CmdletBinding()]
param(
    [string]$ApiBaseUrl = "http://127.0.0.1:8000",
    [ValidateSet("G5", "G6", "G7")]
    [string[]]$Stages = @("G5", "G6", "G7")
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$configPath = Join-Path $repoRoot "config/ai-prompts/g5-g6-g7-signin-v5.json"
if (-not (Test-Path -LiteralPath $configPath)) {
    throw "Prompt pack not found: $configPath"
}

function Invoke-JsonApiRequest {
    param(
        [Parameter(Mandatory = $true)][ValidateSet("Get", "Post", "Patch", "Put")][string]$Method,
        [Parameter(Mandatory = $true)][string]$Uri,
        [hashtable]$Headers = @{},
        [AllowNull()][string]$BodyJson
    )

    # Write UTF-8 bytes directly to the request stream. Windows PowerShell 5.1
    # can coerce a byte[] passed to Invoke-RestMethod -Body through the system
    # ANSI encoding, corrupting non-ASCII prompt text before it reaches the API.
    $request = [System.Net.HttpWebRequest]::Create($Uri)
    $request.Method = $Method
    $request.ContentType = "application/json; charset=utf-8"
    $request.Accept = "application/json"
    foreach ($headerName in $Headers.Keys) {
        $request.Headers[$headerName] = [string]$Headers[$headerName]
    }

    # In Windows PowerShell 5.1, an omitted optional [string] parameter
    # can be bound as an empty string. Check whether the caller actually
    # supplied BodyJson so GET requests never attempt GetRequestStream().
    $hasRequestBody = $PSBoundParameters.ContainsKey("BodyJson")
    if ($hasRequestBody -and $null -ne $BodyJson) {
        if ($Method -eq "Get") {
            throw "GET requests must not include a request body."
        }
        $bodyBytes = [System.Text.Encoding]::UTF8.GetBytes($BodyJson)
        $request.ContentLength = $bodyBytes.Length
        $requestStream = $request.GetRequestStream()
        try {
            $requestStream.Write($bodyBytes, 0, $bodyBytes.Length)
        }
        finally {
            $requestStream.Dispose()
            $bodyBytes = $null
        }
    }

    try {
        $response = $request.GetResponse()
    }
    catch [System.Net.WebException] {
        $errorResponse = $_.Exception.Response
        if ($null -ne $errorResponse) {
            $errorStream = $errorResponse.GetResponseStream()
            if ($null -ne $errorStream) {
                $reader = [System.IO.StreamReader]::new(
                    $errorStream,
                    [System.Text.Encoding]::UTF8
                )
                try {
                    $errorBody = $reader.ReadToEnd()
                }
                finally {
                    $reader.Dispose()
                }
                throw "API request failed ($([int]$errorResponse.StatusCode)): $errorBody"
            }
        }
        throw
    }

    $responseStream = $response.GetResponseStream()
    $reader = [System.IO.StreamReader]::new(
        $responseStream,
        [System.Text.Encoding]::UTF8
    )
    try {
        $responseText = $reader.ReadToEnd()
    }
    finally {
        $reader.Dispose()
        $response.Dispose()
    }

    if ([string]::IsNullOrWhiteSpace($responseText)) {
        return $null
    }
    return ($responseText | ConvertFrom-Json)
}

function ConvertTo-CanonicalJson {
    param([AllowNull()][object]$Value)

    if ($null -eq $Value) {
        return "null"
    }

    if ($Value -is [System.Collections.IDictionary]) {
        $parts = @()
        foreach ($key in ($Value.Keys | Sort-Object -CaseSensitive)) {
            $keyJson = ConvertTo-Json -InputObject ([string]$key) -Compress
            $parts += ($keyJson + ":" + (ConvertTo-CanonicalJson -Value $Value[$key]))
        }
        return "{" + ($parts -join ",") + "}"
    }

    if ($Value -is [System.Array] -or ($Value -is [System.Collections.IList] -and $Value -isnot [string])) {
        $parts = @()
        foreach ($item in $Value) {
            $parts += (ConvertTo-CanonicalJson -Value $item)
        }
        return "[" + ($parts -join ",") + "]"
    }

    if ($Value -is [System.Management.Automation.PSCustomObject]) {
        $parts = @()
        foreach ($property in ($Value.PSObject.Properties | Sort-Object -Property Name -CaseSensitive)) {
            $keyJson = ConvertTo-Json -InputObject ([string]$property.Name) -Compress
            $parts += ($keyJson + ":" + (ConvertTo-CanonicalJson -Value $property.Value))
        }
        return "{" + ($parts -join ",") + "}"
    }

    return ConvertTo-Json -InputObject $Value -Depth 100 -Compress
}

$config = Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
$selectedPrompts = @($config.prompts | Where-Object { $Stages -contains $_.stage })
if ($selectedPrompts.Count -eq 0) {
    throw "No prompt stages selected. Choose one or more of G5, G6, G7."
}
$api = $ApiBaseUrl.TrimEnd("/") + "/api/v1"

Write-Host "GameTest AI prompt configuration"
Write-Host "Stages: $($Stages -join ', ')"
Write-Host "API: $api"
Write-Host "Organization: $($config.target.organization_name) ($($config.target.organization_id))"
Write-Host "No provider, model, credential, project data, or AI Review setting will be changed."

$email = Read-Host "GameTest AI account email"
$securePassword = Read-Host "Password (input is hidden)" -AsSecureString
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
try {
    $password = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    $email = $email.Trim()
    $loginBody = @{ email = $email; password = $password } | ConvertTo-Json -Compress
    
    $login = Invoke-JsonApiRequest -Method Post -Uri "$api/auth/login" -BodyJson $loginBody
    $token = $login.data.access_token
}
finally {
    if ($bstr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }
    $password = $null
    $loginBody = $null
    
    $securePassword.Dispose()
}

if ([string]::IsNullOrWhiteSpace($token)) {
    throw "Login succeeded without an access token."
}
$headers = @{ Authorization = "Bearer $token" }

try {
    $organizations = (Invoke-JsonApiRequest -Method Get -Uri "$api/me/organizations" -Headers $headers).data
    $organization = @($organizations | Where-Object {
        $_.id -eq $config.target.organization_id -and $_.name -eq $config.target.organization_name
    }) | Select-Object -First 1
    if ($null -eq $organization) {
        throw "The signed-in account cannot access the expected GameTest AI organization. No prompt data was changed."
    }

    $existingPrompts = (Invoke-JsonApiRequest -Method Get -Uri "$api/organizations/$($config.target.organization_id)/prompts" -Headers $headers).data
    foreach ($prompt in $selectedPrompts) {
        $template = $null

        if ($prompt.stage -eq "G5") {
            $template = @($existingPrompts | Where-Object { $_.id -eq $prompt.existing_template_id }) | Select-Object -First 1
            if ($null -eq $template) {
                throw "G5 template ID $($prompt.existing_template_id) was not found. Refusing to create a duplicate G5 template."
            }
            if ($template.code -ne $prompt.code -or $template.business_type -ne $prompt.business_type) {
                throw "G5 template identity/type mismatch. No prompt version was written."
            }
        }
        else {
            $matches = @($existingPrompts | Where-Object {
                $_.organization_id -eq $config.target.organization_id -and
                $_.code -eq $prompt.code -and
                $_.business_type -eq $prompt.business_type
            })
            if ($matches.Count -gt 1) {
                throw "Multiple organization prompts match $($prompt.stage). Refusing ambiguous update."
            }
            if ($matches.Count -eq 1) {
                $template = $matches[0]
            }
        }

        if ($null -eq $template) {
            $createSummary = if ($prompt.stage -eq "G5") {
                "Install G5 requirement analysis schema 2.0 with module_key ownership"
            } else {
                "Install audited G5-G7 contract for Daily Sign-in System V5"
            }
            $createBody = @{
                code = $prompt.code
                name = $prompt.name
                description = $prompt.description
                business_type = $prompt.business_type
                template_text = $prompt.template_text
                variables_schema = $prompt.variables_schema
                output_schema = $prompt.output_schema
                change_summary = $createSummary
            } | ConvertTo-Json -Depth 100
            $created = Invoke-JsonApiRequest -Method Post -Uri "$api/organizations/$($config.target.organization_id)/prompts" -Headers $headers -BodyJson $createBody
            $template = $created.data.template
            Write-Host "CREATED $($prompt.stage): template=$($template.id), version=1"
            continue
        }

        if (-not $template.is_enabled) {
            $enableBody = @{ is_enabled = $true } | ConvertTo-Json -Compress
            Invoke-JsonApiRequest -Method Patch -Uri "$api/organizations/$($config.target.organization_id)/prompts/$($template.id)" -Headers $headers -BodyJson $enableBody | Out-Null
            Write-Host "ENABLED $($prompt.stage) template $($template.id)"
        }

        $versions = (Invoke-JsonApiRequest -Method Get -Uri "$api/organizations/$($config.target.organization_id)/prompts/$($template.id)/versions" -Headers $headers).data
        $sameVersion = $false
        foreach ($version in $versions) {
            $sameText = $version.template_text -ceq $prompt.template_text
            $sameVariables = (ConvertTo-CanonicalJson -Value $version.variables_schema) -ceq (ConvertTo-CanonicalJson -Value $prompt.variables_schema)
            $sameOutput = (ConvertTo-CanonicalJson -Value $version.output_schema) -ceq (ConvertTo-CanonicalJson -Value $prompt.output_schema)
            if ($sameText -and $sameVariables -and $sameOutput) {
                $sameVersion = $true
                break
            }
        }

        if ($sameVersion) {
            Write-Host "UNCHANGED $($prompt.stage): matching prompt text and schemas already exist."
            continue
        }

        $changeSummary = if ($prompt.stage -eq "G5") {
            "G5 schema 2.0: multi-module output, server-owned module IDs, structured questions."
        } elseif ($prompt.stage -eq "G6") {
            "G6 points-only output; server derives each TestPoint module from its source business rule."
        } else {
            "Audited G5-G7 contract for Daily Sign-in System V5; aligned with current executor validator."
        }
        $versionBody = @{
            template_text = $prompt.template_text
            variables_schema = $prompt.variables_schema
            output_schema = $prompt.output_schema
            change_summary = $changeSummary
        } | ConvertTo-Json -Depth 100
        $createdVersion = Invoke-JsonApiRequest -Method Post -Uri "$api/organizations/$($config.target.organization_id)/prompts/$($template.id)/versions" -Headers $headers -BodyJson $versionBody
        Write-Host "VERSIONED $($prompt.stage): template=$($template.id), version=$($createdVersion.data.version_no), version_id=$($createdVersion.data.id)"
    }

    # Verify the persisted G5 template and immutable version through the authenticated API.
    $g5Prompt = @($selectedPrompts | Where-Object { $_.stage -eq "G5" }) | Select-Object -First 1
    if ($null -ne $g5Prompt) {
        $promptsAfter = (Invoke-JsonApiRequest -Method Get -Uri "$api/organizations/$($config.target.organization_id)/prompts" -Headers $headers).data
        $g5Template = @($promptsAfter | Where-Object { $_.id -eq $g5Prompt.existing_template_id }) | Select-Object -First 1
        if ($null -eq $g5Template) {
            throw "G5 prompt template disappeared after configuration."
        }
        if (-not $g5Template.is_enabled) {
            throw "G5 prompt template is not enabled after configuration."
        }

        $persistedVersions = (Invoke-JsonApiRequest -Method Get -Uri "$api/organizations/$($config.target.organization_id)/prompts/$($g5Template.id)/versions" -Headers $headers).data
        $matchingVersions = @($persistedVersions | Where-Object {
            $_.template_text -ceq $g5Prompt.template_text -and
            (ConvertTo-CanonicalJson -Value $_.variables_schema) -ceq (ConvertTo-CanonicalJson -Value $g5Prompt.variables_schema) -and
            (ConvertTo-CanonicalJson -Value $_.output_schema) -ceq (ConvertTo-CanonicalJson -Value $g5Prompt.output_schema)
        })
        if ($matchingVersions.Count -eq 0) {
            throw "Persisted G5 PromptVersion content or schemas do not match the repository prompt pack."
        }

        $latestVersion = $persistedVersions | Sort-Object -Property version_no -Descending | Select-Object -First 1
        $latestMatches = @($matchingVersions | Where-Object { $_.id -eq $latestVersion.id })
        if ($latestMatches.Count -eq 0) {
            throw "A newer G5 PromptVersion exists; the repository schema 2.0 prompt is not the latest default version."
        }

        Write-Host "VERIFIED G5: template=$($g5Template.id), enabled=$($g5Template.is_enabled), version=$($latestVersion.version_no), version_id=$($latestVersion.id), text/schema=match"
    }

    # Verify the persisted G6 points-only contract and require it to be the latest immutable version.
    $g6Prompt = @($selectedPrompts | Where-Object { $_.stage -eq "G6" }) | Select-Object -First 1
    if ($null -ne $g6Prompt) {
        $promptsAfter = (Invoke-JsonApiRequest -Method Get -Uri "$api/organizations/$($config.target.organization_id)/prompts" -Headers $headers).data
        $g6Templates = @($promptsAfter | Where-Object {
            $_.organization_id -eq $config.target.organization_id -and
            $_.code -eq $g6Prompt.code -and
            $_.business_type -eq $g6Prompt.business_type
        })
        if ($g6Templates.Count -ne 1) {
            throw "Expected exactly one organization G6 prompt template; found $($g6Templates.Count)."
        }
        $g6Template = $g6Templates[0]
        if (-not $g6Template.is_enabled) {
            throw "G6 prompt template is not enabled after configuration."
        }
        $g6Versions = (Invoke-JsonApiRequest -Method Get -Uri "$api/organizations/$($config.target.organization_id)/prompts/$($g6Template.id)/versions" -Headers $headers).data
        $g6Matches = @($g6Versions | Where-Object {
            $_.template_text -ceq $g6Prompt.template_text -and
            (ConvertTo-CanonicalJson -Value $_.variables_schema) -ceq (ConvertTo-CanonicalJson -Value $g6Prompt.variables_schema) -and
            (ConvertTo-CanonicalJson -Value $_.output_schema) -ceq (ConvertTo-CanonicalJson -Value $g6Prompt.output_schema)
        })
        if ($g6Matches.Count -eq 0) {
            throw "Persisted G6 PromptVersion content or schemas do not match the repository points-only contract."
        }
        $g6Latest = $g6Versions | Sort-Object -Property version_no -Descending | Select-Object -First 1
        if (@($g6Matches | Where-Object { $_.id -eq $g6Latest.id }).Count -eq 0) {
            throw "A newer G6 PromptVersion exists; the repository points-only contract is not the latest default version."
        }
        Write-Host "VERIFIED G6: template=$($g6Template.id), enabled=$($g6Template.is_enabled), version=$($g6Latest.version_no), version_id=$($g6Latest.id), text/schema=match"
    }

    Write-Host ""
    Write-Host "Prompt configuration and persisted-content verification completed successfully."
}
finally {
    try {
        Invoke-JsonApiRequest -Method Post -Uri "$api/auth/logout" -Headers $headers | Out-Null
    }
    catch {
        # Access-token expiry remains bounded; never print token or request headers.
    }
    $token = $null
    $headers = $null
}